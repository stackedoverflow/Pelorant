from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pelorant_evals.metrics.answer_key import parse_key
from pelorant_evals.metrics.breakdown import UNEXPLAINED, breakdown
from pelorant_evals.metrics.compare import Answered, compare, lost_stage
from pelorant_evals.metrics.records import Stage
from pelorant_evals.metrics.score import score_answer

Make = Callable[..., Any]
KEY = parse_key({"type": "number", "value": "8", "unit": "day"})


def stage(name: str, start: int, duration: int, cost: int = 0) -> Stage:
    return Stage.model_validate(
        {
            "name": name,
            "status": "ok",
            "start_us": start,
            "duration_us": duration,
            "out_count": None,
            "cost_nano": cost,
        }
    )


def test_parallel_stages_count_once_and_the_remainder_is_shown(make_trace: Make) -> None:
    stages = (
        stage("auth", 5, 10, 1),
        stage("dense", 20, 30),
        stage("keyword", 25, 40),
        stage("generate", 70, 50, 8),
    )
    trace = make_trace([], total_us=100, cost_nano=12).model_copy(update={"stages": stages})
    out = breakdown(trace)
    got = [(r.stage, r.charged_us, r.overlapped_us, r.outside_total_us, r.cost_nano) for r in out.rows]
    assert got == [
        ("auth", 10, 0, 0, 1), ("dense", 30, 0, 0, 0), ("keyword", 15, 25, 0, 0),
        ("generate", 30, 0, 20, 8), (UNEXPLAINED, 15, 0, 0, 3),
    ]  # fmt: skip
    assert out.rows[-1].gaps == ((0, 5), (15, 20), (65, 70))


def test_stages_claiming_more_than_the_answer_cost_show_a_negative_row(make_trace: Make) -> None:
    trace = make_trace([], cost_nano=1).model_copy(update={"stages": (stage("generate", 0, 5, 4),)})
    assert breakdown(trace).rows[-1].cost_nano == -3


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    st.lists(st.tuples(st.integers(0, 200), st.integers(0, 200), st.integers(0, 9)), max_size=8),
    st.integers(0, 250),
    st.integers(0, 50),
)
def test_the_rows_always_add_up_exactly(
    make_trace: Make, spans: list[tuple[int, int, int]], total: int, cost: int
) -> None:
    names = ("auth", "scope", "release", "embed", "dense", "keyword", "fusion", "rerank")
    stages = tuple(stage(names[i], *span) for i, span in enumerate(spans))
    out = breakdown(make_trace([], total_us=total, cost_nano=cost).model_copy(update={"stages": stages}))
    assert sum(r.charged_us for r in out.rows) == total
    assert sum(r.cost_nano for r in out.rows) == cost
    assert out.rows[-1].charged_us == sum(b - a for a, b in out.rows[-1].gaps)
    for r in out.rows[:-1]:
        assert min(r.charged_us, r.overlapped_us, r.outside_total_us) >= 0
        assert r.charged_us + r.overlapped_us + r.outside_total_us == r.duration_us


@pytest.fixture
def answered(make_passage: Make, make_trace: Make, gold: Make) -> Callable[..., Answered]:
    def build(
        q: str, text: str = "8 days [1].", fate: str = "cited", groups: tuple[str, ...] = (), **kw: Any
    ) -> Answered:
        fused = {} if fate == "missing" else {"fused_rank": 1, "rerank_rank": 1}
        passages = [] if fate == "missing" else [make_passage("a", fate=fate, **fused)]
        truth = gold((0, 10), question_id=q)
        checks = [{"check": "source_exists", "result": "pass"}]
        claim = {"index": 0, "span": {"start": 0, "end": 1}, "passages": ["a"], "checks": checks}
        claims = [claim] if fate == "cited" else []
        trace_id = f"{kw.pop('release', 'l')}-{q}"
        trace = make_trace(passages, question_id=q, trace_id=trace_id, claims=claims, **kw)
        card = score_answer(trace, truth, KEY, text, "how many days", 10_000)
        return Answered(None, groups, trace, truth, card)

    return build


@pytest.mark.parametrize(
    ("kw", "stage_name"),
    [
        ({"fate": "missing", "text": "5 days [1]."}, "retrieval"),
        ({"fate": "dropped_by_reranker", "text": "5 days [1]."}, "reranking"),
        ({"fate": "over_budget", "text": "5 days [1]."}, "packing"),
        ({"fate": "access_blocked", "text": "5 days [1]."}, "access"),
        ({"text": "5 days [1]."}, "generation"),
        ({"outcome": "refused", "text": ""}, "refusal"),
        ({"outcome": "error", "answer": None, "fate": "missing"}, "failed"),
        ({}, None),
    ],
)
def test_the_stage_that_lost_a_question(answered: Make, kw: dict[str, Any], stage_name: str | None) -> None:
    assert lost_stage(answered("q", **kw)) == stage_name


def test_comparison_names_what_was_fixed_broken_and_still_failing(answered: Make) -> None:
    wrong = "5 days [1]."
    live = [
        answered("fixed", text=wrong), answered("broken", groups=("numeric",)), answered("still", text=wrong),
        answered("fine"), answered("only-live"),
    ]  # fmt: skip
    candidate = [
        answered("fixed", release="c"),
        answered("broken", release="c", fate="dropped_by_reranker", text=wrong, groups=("numeric",)),
        answered("still", release="c", text=wrong),
        answered("fine", release="c"),
    ]
    out = compare(live, candidate, seed=1)
    everyone, numeric = out.movements
    assert (everyone.group, everyone.fixed, everyone.broken, everyone.still_failing) == (
        "all", ("fixed",), ("broken",), ("still",),
    )  # fmt: skip
    assert (numeric.group, numeric.broken, numeric.fixed) == ("numeric", ("broken",), ())
    broken = next(q for q in out.questions if q.question_id == "broken")
    assert (broken.lost_before, broken.lost_now) == (None, "reranking")
    assert (broken.live_trace_id, broken.candidate_trace_id) == ("l-broken", "c-broken")
    [(before, after)] = broken.evidence
    assert (before.lost_at, after.lost_at) == (None, "reranking")
    assert {q.question_id for q in out.questions} == {"fixed", "broken", "still"}
    assert out.unpaired == ("only-live",)
    rows = {(r.metric, r.group): r for r in out.rows}
    correct = rows[("answer.correct", "all")]
    assert (correct.live.value, correct.candidate.value, correct.change.value) == (0.5, 0.5, 0.0)
    assert correct.live.questions == 4
    assert rows[("answer.correct", "numeric")].change.value == -1.0
    # Lower is better here, so a candidate that refuses no more often reads as no change.
    assert rows[("refusal.wrong_refusal", "numeric")].change.value == 0.0
    recall = rows[("context.evidence_recall", "numeric")]
    assert (recall.live.value, recall.candidate.value, recall.change.value) == (1.0, 0.0, -1.0)
    assert rows[("answer.complete", "all")].change.value is None


def test_releases_must_be_compared_on_the_same_question(answered: Make) -> None:
    with pytest.raises(ValueError, match="disagree"):
        compare([answered("q")], [answered("q", groups=("x",))], seed=1)
    with pytest.raises(ValueError, match="twice"):
        compare([answered("q"), answered("q")], [], seed=1)
