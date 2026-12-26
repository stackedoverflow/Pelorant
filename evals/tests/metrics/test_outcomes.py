"""Answer, citation, refusal, speed and trace metrics, and the whole scorecard."""

from collections.abc import Callable
from typing import Any

import pytest
from pelorant_evals.metrics.answer_key import VerdictKind, parse_key
from pelorant_evals.metrics.outcomes import (
    citation_recall,
    citation_right_source,
    over_budget,
    trace_complete,
    wrong_answer,
    wrong_refusal,
)  # fmt: skip
from pelorant_evals.metrics.result import METRICS, Reason
from pelorant_evals.metrics.score import Scorecard, score_answer

Make = Callable[..., Any]
KEY = parse_key({"type": "number", "value": "8", "unit": "day"})
REFUSAL = parse_key({"type": "refusal", "reason": "not_in_sources"})


def claim(index: int, *passages: str, exists: str = "pass") -> dict[str, Any]:
    checks = [{"check": "source_exists", "result": exists}]
    return {"index": index, "span": {"start": 0, "end": 1}, "passages": list(passages), "checks": checks}


def card(make_passage: Make, make_trace: Make, gold: Make, text: str = "8 days [1].", **kw: Any) -> Scorecard:
    passages = [make_passage("a", fused_rank=1, rerank_rank=1, fate="cited", prompt_position=1)]
    trace = make_trace(passages, claims=[claim(0, "a")], **kw)
    return score_answer(trace, gold((0, 10)), KEY, text, "how many days", 10_000)


def test_a_good_answer(make_passage: Make, make_trace: Make, gold: Make) -> None:
    good = card(make_passage, make_trace, gold)
    assert good.verdict.verdict is VerdictKind.RIGHT
    values = {r.metric: r.value for r in good.results}
    assert values["answer.correct"] == 1.0
    assert values["citation.recall"] == 1.0
    assert values["citation.right_source"] == 1.0
    assert values["refusal.wrong_refusal"] == 0.0
    assert values["refusal.wrong_answer"] is None
    assert values["speed.over_budget"] == 0.0
    assert values["trace.complete"] == 1.0
    assert good.journeys[0].lost_at is None
    # Every per-answer metric appears exactly once, in the registry's names.
    per_answer = {m for m, s in METRICS.items() if s.stage not in ("parsing", "chunking")}
    assert sorted(values) == sorted(per_answer)


@pytest.mark.parametrize(
    "kw",
    [
        {"outcome": "error", "error_code": "timeout", "answer": None},
        {"outcome": "incomplete"},
        {"outcome": "access_removed"},
        {"answer": None},
        {"answer": {"text_ref": "s", "finish": "stop", "tokens": 0, "lead_missing": False}},
    ],
)
def test_a_failed_request_takes_the_worst_outcome_scores(
    make_passage: Make, make_trace: Make, gold: Make, kw: dict[str, Any]
) -> None:
    failed = card(make_passage, make_trace, gold, **kw)
    values = {r.metric: r.value for r in failed.results}
    assert values["answer.correct"] == 0.0
    assert values["citation.recall"] == 0.0
    assert values["citation.right_source"] == 0.0
    assert values["refusal.wrong_refusal"] == 1.0
    assert values["speed.over_budget"] == 1.0


def test_blank_answer_text_is_a_failure(make_passage: Make, make_trace: Make, gold: Make) -> None:
    values = {r.metric: r.value for r in card(make_passage, make_trace, gold, text="  ").results}
    assert (values["answer.correct"], values["speed.over_budget"]) == (0.0, 1.0)


def test_refusals_are_reported_separately(make_trace: Make, gold: Make) -> None:
    refused, answered = make_trace([], outcome="refused"), make_trace([])
    answerable, unanswerable = gold((0, 10)), gold(answerable=False, evidence=())
    assert wrong_refusal(refused, answerable).value == 1.0
    assert wrong_refusal(answered, answerable).value == 0.0
    assert wrong_refusal(refused, unanswerable).reason is Reason.NOT_APPLICABLE
    assert wrong_answer(answered, unanswerable).value == 1.0
    assert wrong_answer(refused, unanswerable).value == 0.0
    assert wrong_answer(refused, answerable).reason is Reason.NOT_APPLICABLE
    assert wrong_answer(make_trace([], outcome="error"), unanswerable).value == 1.0
    good = score_answer(refused, unanswerable, REFUSAL, "", "q", 10_000)
    assert good.result("answer.correct").value == 1.0
    assert good.result("citation.recall").reason is Reason.REFUSED


def test_a_key_that_contradicts_the_gold_or_a_wrong_trace_is_an_error(make_trace: Make, gold: Make) -> None:
    with pytest.raises(ValueError, match="disagree"):
        score_answer(make_trace([]), gold((0, 10)), REFUSAL, "x", "q", 1)
    with pytest.raises(ValueError, match="answers q9"):
        score_answer(make_trace([], question_id="q9"), gold((0, 10)), KEY, "x", "q", 1)


def test_citations(make_passage: Make, make_trace: Make, gold: Make) -> None:
    trace = make_trace(
        [make_passage("a"), make_passage("b", document_id="E")],
        claims=[claim(0, "a", "b"), claim(1), claim(2, "ghost", exists="fail"), claim(3, "a")],
    )
    recall = citation_recall(trace)
    assert recall.value == 0.5
    assert [p.note for p in recall.parts][1:3] == ["no citation", "invented source"]
    right = citation_right_source(trace, gold((0, 10)))
    assert (right.numerator, right.denominator) == (2, 4)
    assert citation_recall(make_trace([])).reason is Reason.NO_CLAIMS
    assert citation_right_source(make_trace([]), gold((0, 10))).reason is Reason.NO_CITATIONS


@pytest.mark.parametrize(("total_us", "over"), [(1_000_000, 0.0), (1_000_001, 1.0)])
def test_the_time_budget_is_inclusive(make_trace: Make, total_us: int, over: float) -> None:
    assert over_budget(make_trace([], total_us=total_us), 1000).value == over


def test_an_incomplete_trace(make_trace: Make) -> None:
    result = trace_complete(make_trace([], complete=False, missing=["rerank"]))
    assert result.value == 0.0
    assert result.parts[0].ref == "rerank"
    assert trace_complete(make_trace([], missing=["rerank"])).value == 0.0
    assert trace_complete(make_trace([], complete=False)).value == 0.0
