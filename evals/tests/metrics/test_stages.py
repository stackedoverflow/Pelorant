"""Hand-worked retrieval, reranking, context, parsing and chunking cases."""

from collections.abc import Callable
from typing import Any

import pytest
from pelorant_evals.metrics import corpus
from pelorant_evals.metrics.query import (
    context_metrics,
    dense_order,
    fused_order,
    journeys,
    keyword_order,
    mrr,
    ndcg,
    pack,
    recall,
    rerank_effect,
    rerank_metrics,
    reranked_order,
)  # fmt: skip
from pelorant_evals.metrics.records import Chunk, EvidenceSpan, Gold, Passage, Span, Trace, resolve_quote
from pelorant_evals.metrics.result import MetricResult, Reason

Make = Callable[..., Any]


def by_name(results: list[MetricResult]) -> dict[str, MetricResult]:
    return {r.metric: r for r in results}


def reranked_trace(make_passage: Make, make_trace: Make, **kw: Any) -> Trace:
    """Keep 2 of 4. The reranker lifts `c` (evidence) from 3rd and drops `b` (evidence) from 2nd."""
    trace: Trace = make_trace(
        [
            make_passage(
                "a", 0, 10, fused_rank=1, rerank_rank=1, prompt_position=1, fate="cited", dense_rank=2
            ),
            make_passage(
                "b", 100, 110, fused_rank=2, rerank_rank=4, fate="dropped_by_reranker", dense_rank=1
            ),
            make_passage(
                "c",
                200,
                210,
                fused_rank=3,
                rerank_rank=2,
                prompt_position=2,
                fate="in_prompt",
                keyword_rank=1,
            ),
            make_passage("d", 300, 310, fused_rank=4, rerank_rank=3, fate="dropped_by_reranker"),
        ],
        **kw,
    )
    return trace


def test_reranking_shows_what_moved_in_and_what_was_pushed_out(
    make_passage: Make, make_trace: Make, gold: Make
) -> None:
    trace = reranked_trace(make_passage, make_trace)
    truth: Gold = gold((100, 110), (200, 210))
    got = by_name(rerank_metrics(trace, truth))
    assert got["rerank.promoted"].value == 0.5
    assert got["rerank.demoted"].value == 0.5
    assert [p.credit for p in got["rerank.promoted"].parts] == [0.0, 1.0]
    assert [p.credit for p in got["rerank.demoted"].parts] == [1.0, 0.0]
    assert got["rerank.promoted"].parts[1].note == "c"
    # Fused ranks 2 and 3 become reranked ranks 4 and 2.
    ideal = 1 + 0.6309297535714575
    before, after = (0.6309297535714575 + 0.5) / ideal, (0.6309297535714575 + 0.43067655807339306) / ideal
    assert got["rerank.ndcg_change"].value == pytest.approx(after - before)
    effect = rerank_effect(trace)
    assert effect is not None
    assert (effect.moved_in, effect.moved_out, effect.replay_matches) == (("c",), ("b",), True)


def test_a_prompt_that_packing_cannot_rebuild_is_flagged(make_passage: Make, make_trace: Make) -> None:
    effect = rerank_effect(reranked_trace(make_passage, make_trace, keep=1))
    assert effect is not None
    assert not effect.replay_matches


@pytest.mark.parametrize(
    "kw",
    [{"statuses": {"rerank": "timed_out"}}, {"degraded": ["rerank"]}, {"statuses": {"rerank": "skipped"}}],
)
def test_a_reranker_that_did_not_run_has_no_effect_to_report(
    make_passage: Make, make_trace: Make, gold: Make, kw: dict[str, Any]
) -> None:
    trace = reranked_trace(make_passage, make_trace, **kw)
    assert {r.reason for r in rerank_metrics(trace, gold((100, 110)))} == {Reason.RERANKER_DID_NOT_RUN}
    assert reranked_order(trace) == fused_order(trace)


def test_each_stage_has_its_own_ranking_and_journey(make_passage: Make, make_trace: Make, gold: Make) -> None:
    trace = reranked_trace(make_passage, make_trace)
    assert [p.chunk_id for p in dense_order(trace)] == ["b", "a"]
    assert [p.chunk_id for p in keyword_order(trace)] == ["c"]
    truth = gold((0, 10), (100, 110), (200, 210), (900, 910))
    lost = [(j.fused_rank, j.reranked_rank, j.prompt_position, j.lost_at) for j in journeys(trace, truth)]
    assert lost == [
        (1, 1, 1, "citation"),
        (2, 4, None, "reranking"),
        (3, 2, 2, "citation"),
        (None, None, None, "retrieval"),
    ]


@pytest.mark.parametrize(
    ("fate", "stage"),
    [("over_budget", "packing"), ("access_blocked", "access"), ("not_retrieved_far_enough", "retrieval")],
)
def test_the_stage_that_lost_the_evidence_is_named(
    make_passage: Make, make_trace: Make, gold: Make, fate: str, stage: str
) -> None:
    [journey] = journeys(make_trace([make_passage("a", fused_rank=1, fate=fate)]), gold((0, 10)))
    assert journey.lost_at == stage


def test_recall_at_k_counts_only_the_first_k(make_passage: Make, make_trace: Make, gold: Make) -> None:
    trace = make_trace([make_passage(f"c{i}", i * 20, i * 20 + 10, fused_rank=i + 1) for i in range(3)])
    truth = gold((0, 10), (40, 50))
    assert recall(trace, truth, fused_order(trace), 2).value == 0.5
    assert recall(trace, truth, fused_order(trace), 3).value == 1.0
    assert mrr(trace, gold((40, 50)), fused_order(trace)).value == pytest.approx(1 / 3)


def test_tied_ranks_break_by_chunk_id(make_passage: Make, make_trace: Make) -> None:
    trace = make_trace([make_passage("b", fused_rank=1), make_passage("a", fused_rank=1)])
    assert [p.chunk_id for p in fused_order(trace)] == ["a", "b"]


def test_evidence_must_be_whole_in_one_chunk_of_the_right_version(
    make_passage: Make, make_trace: Make, gold: Make
) -> None:
    truth = gold((5, 15))
    for passages, value in [
        ([make_passage("a", 0, 10, fused_rank=1), make_passage("b", 10, 20, fused_rank=2)], 0.0),
        ([make_passage("a", 0, 20, fused_rank=1, version="2")], 0.0),
        ([make_passage("a", 0, 20, fused_rank=1, document_id="E")], 0.0),
        # Two spans joined by one newline are continuous text.
        ([make_passage("a", fused_rank=1, spans=[{"start": 0, "end": 9}, {"start": 10, "end": 20}])], 1.0),
        ([make_passage("a", fused_rank=1, spans=[{"start": 0, "end": 8}, {"start": 12, "end": 20}])], 0.0),
    ]:
        trace = make_trace(passages)
        assert recall(trace, truth, fused_order(trace)).value == value


def test_one_requirement_is_credited_once_and_chunk_overlap_cannot_exceed_1(
    make_passage: Make, make_trace: Make, gold: Make
) -> None:
    repeated = make_trace([make_passage("a", fused_rank=1), make_passage("b", fused_rank=2)])
    assert ndcg(repeated, gold((0, 10)), fused_order(repeated)).value == 1.0
    both = make_trace([make_passage("a", 0, 30, fused_rank=1)])
    assert ndcg(both, gold((0, 10), (20, 30)), fused_order(both)).value == 1.0


def test_any_evidence_is_one_requirement(make_passage: Make, make_trace: Make, gold: Make) -> None:
    trace = make_trace([make_passage("a", fused_rank=1)])
    either = gold((0, 10), (50, 60), evidence_mode="any")
    result = recall(trace, either, fused_order(trace))
    assert (result.value, result.denominator) == (1.0, 1)
    assert recall(trace, gold((0, 10), (50, 60)), fused_order(trace)).value == 0.5


@pytest.mark.parametrize("kw", [{"evidence": ()}, {"answerable": False}])
def test_nothing_relevant_is_not_measured_never_0_or_1(
    make_passage: Make, make_trace: Make, gold: Make, kw: dict[str, Any]
) -> None:
    trace = reranked_trace(make_passage, make_trace)
    truth = gold((0, 10), **kw)
    results = [
        recall(trace, truth, fused_order(trace)), ndcg(trace, truth, fused_order(trace)),
        mrr(trace, truth, fused_order(trace)), *rerank_metrics(trace, truth), *context_metrics(trace, truth),
    ]  # fmt: skip
    assert [(r.value, r.reason) for r in results] == [(None, Reason.NO_RELEVANT)] * 8


def test_nothing_retrieved_scores_0(make_trace: Make, gold: Make) -> None:
    trace = make_trace([], outcome="error", answer=None)
    truth = gold((0, 10))
    assert recall(trace, truth, fused_order(trace)).value == 0.0
    assert ndcg(trace, truth, fused_order(trace)).value == 0.0
    assert mrr(trace, truth, fused_order(trace)).value == 0.0
    found, wasted = context_metrics(trace, truth)
    assert (found.value, wasted.reason) == (0.0, Reason.NO_PASSAGES)


def test_a_cached_answer_is_not_scored_as_a_retrieval_miss(make_trace: Make, gold: Make) -> None:
    trace = make_trace([], cached_from="t0")
    assert recall(trace, gold((0, 10)), []).reason is Reason.CACHED


def test_context_recall_and_wasted_tokens(make_passage: Make, make_trace: Make, gold: Make) -> None:
    trace = make_trace(
        [
            make_passage("a", 0, 10, fate="cited", prompt_position=1, tokens=100),
            make_passage("b", 100, 110, fate="in_prompt", prompt_position=2, tokens=300),
            make_passage("c", 200, 210, fate="over_budget", tokens=900),
        ]
    )
    found, wasted = context_metrics(trace, gold((0, 10), (200, 210)))
    assert found.value == 0.5
    assert (wasted.value, wasted.numerator, wasted.denominator) == (0.75, 300, 400)


def test_packing_skips_what_will_not_fit_and_what_is_already_there() -> None:
    def p(chunk: str, start: int, end: int, tokens: int) -> Passage:
        return Passage(
            chunk_id=chunk, document_id="D", version="1", spans=(Span(start=start, end=end),), tokens=tokens,
            dense_rank=None, keyword_rank=None, fused_rank=None, rerank_rank=None, rerank_score=None,
            prompt_position=None, fate="in_prompt",
        )  # fmt: skip

    ranked = [p("a", 0, 100, 60), p("big", 200, 300, 50), p("inside", 10, 20, 5), p("d", 400, 500, 40)]
    assert [x.chunk_id for x in pack(ranked, 100)] == ["a", "d"]


def test_text_coverage_counts_repeats() -> None:
    result = corpus.text_coverage("the cat sat on the mat", "the cat sat on mat")
    assert (result.numerator, result.denominator) == (5, 6)
    assert result.parts[0].ref == "the"


def test_table_cells_and_reading_order() -> None:
    cells = corpus.table_cells(
        {("t", 0, 0): "Grade", ("t", 1, 0): "4", ("t", 1, 1): "£5"}, {("t", 0, 0): "Grade ", ("t", 1, 0): "9"}
    )
    assert cells.value == pytest.approx(1 / 3)
    assert corpus.reading_order(["one", "two", "three"], "one two three").value == 1.0
    assert corpus.reading_order(["one", "two", "three"], "two one three").value == 0.5
    assert corpus.reading_order(["one"], "one").reason is Reason.NOTHING_TO_MEASURE
    assert corpus.table_cells({}, {}).reason is Reason.NOTHING_TO_MEASURE


def test_chunking_metrics() -> None:
    def chunk(name: str, start: int, end: int, tokens: int) -> Chunk:
        return Chunk(
            chunk_id=name, document_id="D", version="1", spans=(Span(start=start, end=end),), tokens=tokens
        )

    chunks = [chunk("a", 0, 100, 50), chunk("b", 80, 180, 50)]
    spans = [
        EvidenceSpan(document_id="D", version="1", start=a, end=b)
        for a, b in [(10, 20), (90, 150), (70, 110)]
    ]
    assert corpus.evidence_whole(spans, chunks).value == pytest.approx(2 / 3)
    repeated = corpus.duplication(chunks)
    assert (repeated.numerator, repeated.denominator) == (10, 100)
    assert corpus.duplication([]).reason is Reason.NOTHING_TO_MEASURE


def test_quotes_are_located_in_code_points() -> None:
    span = resolve_quote("D", "1", "£5 a day", "a day")
    assert (span.start, span.end) == (3, 8)
    with pytest.raises(ValueError, match="not found"):
        resolve_quote("D", "1", "text", "absent")
