"""Ranking metrics against `ir_measures`, and the property tests."""

import platform
import random
import sys
from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pelorant_evals.metrics.query import fused_order, mrr, ndcg, recall
from pelorant_evals.metrics.ranking import ndcg_at_k, order_by_score, recall_at_k, reciprocal_rank
from pelorant_evals.metrics.records import Gold, Trace

# ir_measures has no ready-built package for Linux on ARM; everywhere else it must import.
HAS_REFERENCE = sys.platform == "darwin" or platform.machine() == "x86_64"
needs_reference = pytest.mark.skipif(not HAS_REFERENCE, reason="no ir_measures build for Linux on ARM")
if HAS_REFERENCE:
    import ir_measures
    from ir_measures import RR, R, nDCG

KS = (1, 3, 5, 10, 20)


def random_case(rng: random.Random) -> tuple[list[str], dict[str, int]]:
    """A ranking with tied scores, short or empty at times, and graded judgements."""
    docs = [f"d{i:02}" for i in range(30)]
    ranked = rng.sample(docs, rng.choice([0, 1, 2, rng.randint(3, 30)]))
    scored = [(d, rng.choice([0.1, 0.5, 0.9, rng.random()])) for d in ranked]
    grades = {d: rng.choice([0, 0, 1, 1, 2, 3]) for d in rng.sample(docs, rng.randint(1, 12))}
    if not any(grades.values()):
        grades[next(iter(grades))] = 1
    return order_by_score(scored), grades


@needs_reference
def test_matches_ir_measures_on_1000_random_rankings() -> None:
    rng = random.Random(20260101)
    cases = {f"q{i}": random_case(rng) for i in range(1000)}
    qrels = {q: grades for q, (_, grades) in cases.items()}
    # The reference gets our order as distinct scores, so its own tie-break never applies.
    run = {q: {d: float(len(order) - i) for i, d in enumerate(order)} for q, (order, _) in cases.items()}
    measures = [RR, *(R @ k for k in KS), *(nDCG @ k for k in KS)]
    compared = 0
    for metric in ir_measures.iter_calc(measures, qrels, run):
        order, grades = cases[metric.query_id]
        name = str(metric.measure)
        if name == "RR":
            ours = reciprocal_rank(order, grades)
        else:
            fn = recall_at_k if name.startswith("R@") else ndcg_at_k
            ours = fn(order, grades, int(name.split("@")[1]))
        assert ours == pytest.approx(metric.value, abs=1e-9), (metric.query_id, name, order, grades)
        compared += 1
    assert compared == 1000 * len(measures)


@needs_reference
def test_trace_metrics_match_ir_measures_on_1000_random_rankings(
    make_passage: Callable[..., Any], make_trace: Callable[..., Trace], gold: Callable[..., Gold]
) -> None:
    """One span per chunk and one chunk per span, where both definitions are the same thing."""
    rng = random.Random(7)
    cases: dict[str, tuple[Trace, Gold]] = {}
    qrels, run = {}, {}
    for i in range(1000):
        size = rng.randint(1, 20)
        ids = [f"c{n:02}" for n in range(size)]
        order = order_by_score([(c, rng.choice([1.0, 2.0, rng.random()])) for c in ids])
        relevant = rng.sample(range(25), rng.randint(1, 4))  # some were never retrieved
        passages = [
            make_passage(f"c{n:02}", n * 20, n * 20 + 10, fused_rank=order.index(f"c{n:02}") + 1)
            for n in range(size)
        ]
        rng.shuffle(passages)
        q = f"q{i}"
        cases[q] = (make_trace(passages), gold(*((n * 20, n * 20 + 10) for n in relevant)))
        qrels[q] = {f"c{n:02}": 1 for n in relevant}
        run[q] = {c: float(size - rank) for rank, c in enumerate(order)}
    ours = {
        "R@10": lambda t, g: recall(t, g, fused_order(t), 10),
        "nDCG@10": lambda t, g: ndcg(t, g, fused_order(t)),
        "RR": lambda t, g: mrr(t, g, fused_order(t)),
    }
    for metric in ir_measures.iter_calc([R @ 10, nDCG @ 10, RR], qrels, run):
        result = ours[str(metric.measure)](*cases[metric.query_id])
        assert result.value == pytest.approx(metric.value, abs=1e-9), (metric.query_id, str(metric.measure))


@needs_reference
def test_where_the_reference_breaks_ties_differently() -> None:
    """trec_eval puts the higher ID first; our contract puts the lower one first."""
    grades = {"a": 1, "b": 0}
    assert order_by_score([("b", 1.0), ("a", 1.0)]) == ["a", "b"]
    assert reciprocal_rank(["a", "b"], grades) == 1.0
    [theirs] = ir_measures.iter_calc([RR], {"q": grades}, {"q": {"a": 1.0, "b": 1.0}})
    assert theirs.value == 0.5


@needs_reference
def test_no_relevant_documents_is_not_measured_where_the_reference_says_zero() -> None:
    assert recall_at_k(["a"], {"a": 0}, 5) is None
    assert ndcg_at_k(["a"], {}, 5) is None
    assert reciprocal_rank(["a"], {"a": 0}) is None
    [theirs] = ir_measures.iter_calc([R @ 5], {"q": {"a": 0}}, {"q": {"a": 1.0}})
    assert theirs.value == 0.0


def test_hand_worked_values() -> None:
    order, grades = ["x", "a", "y", "b"], {"a": 1, "b": 1, "c": 1}
    assert recall_at_k(order, grades, 3) == pytest.approx(1 / 3)
    assert reciprocal_rank(order, grades) == 0.5
    # (1/log2(3) + 1/log2(5)) / (1 + 1/log2(3) + 1/log2(4))
    assert ndcg_at_k(order, grades, 10) == pytest.approx(0.49818925746641285)


def test_a_repeated_document_earns_nothing_and_keeps_its_place() -> None:
    grades = {"a": 1, "b": 1}
    assert recall_at_k(["a", "a"], grades, 2) == 0.5
    assert ndcg_at_k(["a", "a", "b"], grades, 3) == pytest.approx((1 + 0.5) / (1 + 0.6309297535714575))


def test_a_nan_score_is_refused() -> None:
    with pytest.raises(ValueError, match="not a number"):
        order_by_score([("a", float("nan"))])


DOCS = st.sampled_from([f"d{i}" for i in range(12)])
RANKINGS = st.lists(DOCS, unique=True, max_size=12)
GRADES = st.dictionaries(DOCS, st.integers(0, 3), min_size=1).filter(lambda g: any(g.values()))


def all_metrics(order: list[str], grades: dict[str, int], k: int) -> list[float]:
    values = (recall_at_k(order, grades, k), ndcg_at_k(order, grades, k), reciprocal_rank(order, grades))
    assert all(v is not None for v in values)
    return [v for v in values if v is not None]


@given(RANKINGS, GRADES, st.integers(1, 15))
def test_values_stay_between_0_and_1(order: list[str], grades: dict[str, int], k: int) -> None:
    assert all(0.0 <= v <= 1.0 + 1e-12 for v in all_metrics(order, grades, k))


@given(RANKINGS, GRADES, st.integers(1, 15), st.data())
def test_moving_a_better_document_up_never_lowers_a_metric(
    order: list[str], grades: dict[str, int], k: int, data: st.DataObject
) -> None:
    worse_above = [i for i in range(len(order) - 1) if grades.get(order[i], 0) < grades.get(order[i + 1], 0)]
    if not worse_above:
        return
    i = data.draw(st.sampled_from(worse_above))
    swapped = [*order[:i], order[i + 1], order[i], *order[i + 2 :]]
    for before, after in zip(all_metrics(order, grades, k), all_metrics(swapped, grades, k), strict=True):
        assert after >= before - 1e-12


@given(RANKINGS, GRADES, st.integers(1, 15), st.randoms(use_true_random=False))
def test_shuffling_documents_with_equal_labels_changes_nothing(
    order: list[str], grades: dict[str, int], k: int, rng: random.Random
) -> None:
    shuffled = list(order)
    for label in {grades.get(d, 0) for d in order}:
        slots = [i for i, d in enumerate(order) if grades.get(d, 0) == label]
        moved = [order[i] for i in slots]
        rng.shuffle(moved)
        for i, doc in zip(slots, moved, strict=True):
            shuffled[i] = doc
    assert all_metrics(shuffled, grades, k) == pytest.approx(all_metrics(order, grades, k))


@given(
    st.lists(st.tuples(DOCS, st.sampled_from([0.1, 0.5, 0.9])), unique_by=lambda p: p[0]),
    st.randoms(use_true_random=False),
)
def test_tied_scores_order_the_same_however_they_arrive(
    scored: list[tuple[str, float]], rng: random.Random
) -> None:
    shuffled = list(scored)
    rng.shuffle(shuffled)
    assert order_by_score(shuffled) == order_by_score(scored)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    order=st.permutations(range(8)),
    relevant=st.sets(st.integers(0, 11), min_size=1, max_size=3),
    at=st.integers(0, 6),
)
def test_trace_metrics_only_improve_when_evidence_moves_up(
    make_passage: Callable[..., Any],
    make_trace: Callable[..., Trace],
    gold: Callable[..., Gold],
    order: list[int],
    relevant: set[int],
    at: int,
) -> None:
    if order[at] in relevant or order[at + 1] not in relevant:
        return
    swapped = [*order[:at], order[at + 1], order[at], *order[at + 2 :]]
    truth = gold(*((n * 20, n * 20 + 10) for n in relevant))
    before, after = (
        make_trace(
            [make_passage(f"c{n}", n * 20, n * 20 + 10, fused_rank=i + 1) for i, n in enumerate(ranking)]
        )
        for ranking in (order, swapped)
    )
    for metric in (recall, ndcg, mrr):
        low = metric(before, truth, fused_order(before)).value
        high = metric(after, truth, fused_order(after)).value
        assert low is not None
        assert high is not None
        assert high >= low - 1e-12
