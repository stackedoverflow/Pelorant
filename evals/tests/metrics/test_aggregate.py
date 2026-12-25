import math
import random
import statistics
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from assay_evals.metrics.aggregate import (
    Score,
    aggregate,
    bootstrap,
    by_group,
    latency,
    paired,
    unclear_share,
    wilson,
)  # fmt: skip
from assay_evals.metrics.answer_key import Verdict, VerdictKind, Why
from assay_evals.metrics.result import Reason, measured, not_measured
from hypothesis import given, settings
from hypothesis import strategies as st

METRIC = "answer.correct"


def score(
    i: int, value: float | None, unit: str | None = None, metric: str = METRIC, groups: tuple[str, ...] = ()
) -> Score:
    result = not_measured(metric, Reason.REFUSED) if value is None else measured(metric, value, 1)
    return Score(f"q{i:03}", unit, result, groups)


def test_questions_are_averaged_within_their_unit_first() -> None:
    rows = [score(0, 1.0, "u"), score(1, 1.0, "u"), score(2, 1.0, "u"), score(3, 0.0, "v")]
    out = aggregate(rows, METRIC, "all", seed=1)
    assert (out.value, out.questions, out.units) == (0.5, 4, 2)
    assert out.unit_means == (("u", 1.0), ("v", 0.0))


def test_under_30_questions_is_too_few_to_judge() -> None:
    few = aggregate([score(i, i % 2) for i in range(29)], METRIC, "all", seed=1)
    assert (few.too_few, few.method, few.lower, few.upper) == (True, "none", None, None)
    assert few.value == pytest.approx(14 / 29)
    enough = aggregate([score(i, i % 2) for i in range(30)], METRIC, "all", seed=1)
    assert (enough.too_few, enough.method) == (False, "bootstrap")
    assert enough.lower is not None
    assert enough.upper is not None
    assert enough.lower < 0.5 < enough.upper


Z2 = statistics.NormalDist().inv_cdf(0.975) ** 2


@pytest.mark.parametrize("value", [1.0, 0.0])
def test_identical_units_use_wilson_with_the_unit_count(value: float) -> None:
    # 80 questions in 40 units: the interval must be built on 40. At 0 or 1 its width is z²/(n+z²).
    out = aggregate([score(i, value, f"u{i // 2:02}") for i in range(80)], METRIC, "all", seed=1)
    assert out.method == "wilson"
    width = Z2 / (40 + Z2)
    expected = (1 - width, 1.0) if value else (0.0, width)
    assert out.lower == pytest.approx(expected[0])
    assert out.upper == pytest.approx(expected[1])


def test_wilson_hand_worked() -> None:
    # The textbook 95% interval for 50 of 100.
    assert wilson(0.5, 100) == pytest.approx((0.40383, 0.59617), abs=1e-5)


def test_wilson_for_a_change_metric_stays_on_its_own_scale() -> None:
    rows = [score(i, 0.0, metric="rerank.ndcg_change") for i in range(40)]
    out = aggregate(rows, "rerank.ndcg_change", "all", seed=1)
    assert out.upper == pytest.approx(math.sqrt(Z2 / (40 + Z2)))
    assert out.lower == pytest.approx(-math.sqrt(Z2 / (40 + Z2)))


def test_the_bootstrap_is_10000_percentile_resamples_with_the_recorded_seed() -> None:
    means = [random.Random(3).random() for _ in range(5)] + [0.0, 1.0] * 20
    rng = np.random.default_rng(42)
    drawn = np.asarray(means)[rng.integers(0, len(means), size=(10_000, len(means)))].mean(axis=1)
    lower, upper = np.percentile(drawn, [2.5, 97.5])
    assert bootstrap(means, 42) == (float(lower), float(upper))
    assert bootstrap(means, 43) != bootstrap(means, 42)
    out = aggregate([score(i, v) for i, v in enumerate(means)], METRIC, "all", seed=42)
    assert (out.seed, out.resamples) == (42, 10_000)


@settings(max_examples=20, deadline=None)
@given(st.lists(st.sampled_from([0.0, 0.5, 1.0]), min_size=1, max_size=60), st.randoms(use_true_random=False))
def test_input_order_changes_nothing(values: list[float], rng: random.Random) -> None:
    rows = [score(i, v, f"u{i % 17:02}") for i, v in enumerate(values)]
    shuffled = list(rows)
    rng.shuffle(shuffled)
    assert aggregate(shuffled, METRIC, "all", 5) == aggregate(rows, METRIC, "all", 5)


@settings(max_examples=20, deadline=None)
@given(
    st.lists(
        st.tuples(st.sampled_from([0.0, 0.5, 1.0]), st.sampled_from([0.0, 1.0])), min_size=30, max_size=60
    )
)
def test_swapping_live_and_candidate_flips_the_sign(pairs: list[tuple[float, float]]) -> None:
    live = [score(i, a) for i, (a, _) in enumerate(pairs)]
    candidate = [score(i, b) for i, (_, b) in enumerate(pairs)]
    there, back = paired(live, candidate, METRIC, "all", 9), paired(candidate, live, METRIC, "all", 9)
    assert there.value is not None
    assert there.lower is not None
    assert there.upper is not None
    assert back.value == pytest.approx(-there.value)
    assert back.lower == pytest.approx(-there.upper)
    assert back.upper == pytest.approx(-there.lower)


def test_paired_direction_means_candidate_better() -> None:
    zeros, ones = [score(i, 0.0) for i in range(40)], [score(i, 1.0) for i in range(40)]
    assert paired(zeros, ones, METRIC, "all", 1).value == 1.0
    over = "speed.over_budget"
    slow, fast = (
        [score(i, 1.0, metric=over) for i in range(40)],
        [score(i, 0.0, metric=over) for i in range(40)],
    )
    assert paired(slow, fast, over, "all", 1).value == 1.0


def test_failures_stay_in_the_average_and_unpaired_questions_are_listed() -> None:
    live = [score(0, 1.0), score(1, 1.0), score(2, 1.0)]
    candidate = [score(0, 1.0), score(1, 0.0)]
    out = paired(live, candidate, METRIC, "all", 1)
    assert (out.value, out.questions) == (-0.5, 2)
    assert [q for q, _ in out.not_measured] == ["q002"]
    single = aggregate([score(0, 1.0), score(1, 0.0), score(2, None)], METRIC, "all", 1)
    assert (single.value, single.questions, single.not_measured) == (0.5, 2, (("q002", Reason.REFUSED),))


def test_a_question_listed_twice_is_refused() -> None:
    twice = [score(0, 1.0), score(0, 0.0)]
    with pytest.raises(ValueError, match="twice"):
        aggregate(twice, METRIC, "all", 1)
    with pytest.raises(ValueError, match="twice"):
        paired(twice, twice, METRIC, "all", 1)


def test_groups_get_their_own_counts() -> None:
    rows = [score(i, i % 2, groups=("numeric",) if i < 10 else ("lookup", "hard")) for i in range(40)]
    out = by_group(rows, METRIC, seed=1)
    assert [(a.group, a.questions) for a in out] == [
        ("all", 40),
        ("hard", 30),
        ("lookup", 30),
        ("numeric", 10),
    ]
    record = out[-1].stage_metric()
    assert record == {
        "stage": "answer", "metric": METRIC, "k": None, "group": "numeric", "units": 10,
        "value": 0.5, "lower": None, "upper": None, "method": "none",
    }  # fmt: skip


def test_unclear_share_warns_above_5_percent() -> None:
    def verdicts(unclear: int) -> dict[str, Verdict]:
        kinds = [VerdictKind.UNCLEAR] * unclear + [VerdictKind.RIGHT] * (100 - unclear)
        return {f"q{i}": Verdict(k, Why.MATCH, "x") for i, k in enumerate(kinds)}

    assert unclear_share(verdicts(5))[:2] == (0.05, False)
    assert unclear_share(verdicts(6))[:2] == (0.06, True)
    assert unclear_share({}) == (None, False, ())


def test_latency_percentiles_per_stage(make_trace: Callable[..., Any]) -> None:
    traces = [
        make_trace([], trace_id=f"t{i}", total_us=i * 1000, statuses={"rerank": "skipped"})
        for i in range(1, 101)
    ]
    rows = {r.stage: r for r in latency(traces)}
    assert rows["total"].p50_ms == 50.5
    assert rows["total"].p95_ms == pytest.approx(95.05)
    assert rows["total"].slowest_trace == "t100"
    assert rows["first_token"].samples == 100
    assert "rerank" not in rows
