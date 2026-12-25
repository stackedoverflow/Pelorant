import json
import math
from pathlib import Path
from random import Random
from typing import Any

import numpy as np
import pytest
from assay_evals.gate.interval import (
    BETS,
    Bounds,
    Sample,
    log_capital,
    lower_bound,
    upper_bound,
)
from assay_evals.gate.order import label_order, labelled_units, unit_order
from hypothesis import given, settings
from hypothesis import strategies as st

GOLDEN = Path(__file__).resolve().parents[3] / "contracts" / "golden"
GATE = json.loads((GOLDEN / "gate.json").read_text())

differences = st.lists(
    st.sampled_from([-1.0, -0.5, -1 / 3, 0.0, 0.25, 0.5, 1.0]) | st.floats(-1, 1, allow_nan=False),
    max_size=60,
)


def test_bets_match_golden() -> None:
    assert list(BETS) == pytest.approx(GATE["bets"], rel=1e-15)


@pytest.mark.parametrize("case", GATE["fixed"], ids=lambda c: c["name"])
def test_fixed_golden_vectors(case: dict[str, Any]) -> None:
    sample = Sample.of(case["differences"])
    assert lower_bound(sample) == pytest.approx(case["lower"], abs=1e-9)
    assert upper_bound(sample) == pytest.approx(case["upper"], abs=1e-9)
    for k, expected in case["alarm_upper"].items():
        assert upper_bound(sample, 20.0 * int(k)) == pytest.approx(expected, abs=1e-9)
    for m, expected in case["capital"].items():
        assert math.exp(log_capital(sample, float(m))) == pytest.approx(expected, rel=1e-9)


def test_running_golden_vectors() -> None:
    bounds = Bounds()
    for look in GATE["running"]["looks"]:
        bounds = bounds.after(Sample.of(GATE["running"]["differences"][: look["n"]]))
        for key in ("lower_now", "upper_now", "lower", "upper"):
            assert getattr(bounds, key) == pytest.approx(look[key], abs=1e-9), (look["n"], key)


def test_order_golden_vectors() -> None:
    for case in json.loads((GOLDEN / "order.json").read_text()):
        shuffled = sorted(case["units"], reverse=True)
        assert unit_order(case["seed"], shuffled) == case["order"]
        assert label_order(case["seed"], shuffled) == case["label_order"]


def test_labelled_units_are_the_start_of_the_label_order_rounded_up() -> None:
    units = [f"q{i}" for i in range(31)]
    assert labelled_units(1, units, 2000) == set(label_order(1, units)[:7])
    assert labelled_units(1, units, 0) == set()
    assert labelled_units(1, units, 10_000) == set(units)


def test_capital_far_past_float_range_stays_usable() -> None:
    sample = Sample.of([1.0] * 100_000)
    assert log_capital(sample, 0.0) > 10_000
    assert 0.99 < lower_bound(sample) < 1.0
    assert upper_bound(sample) == 1.0


def test_extremes_and_values_next_to_minus_one() -> None:
    both = Sample.of([-1.0, 1.0])
    assert math.isfinite(log_capital(both, math.nextafter(-1.0, 1.0)))
    assert math.isfinite(log_capital(both, 1.0))
    assert lower_bound(Sample.of([-1.0] * 500)) == -1.0
    assert upper_bound(Sample.of([-1.0] * 500)) < -0.9
    with pytest.raises(ValueError, match="above -1"):
        log_capital(both, -1.0)


@pytest.mark.parametrize("bad", [1.0000001, -1.5, float("nan"), float("inf")])
def test_values_outside_the_bound_are_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="-1 to 1"):
        Sample.of([0.0, bad])


@settings(max_examples=30, deadline=None)
@given(differences)
def test_negating_the_differences_mirrors_the_interval(values: list[float]) -> None:
    sample, mirrored = Sample.of(values), Sample.of([-v for v in values])
    assert lower_bound(mirrored) == -upper_bound(sample)
    assert upper_bound(mirrored) == -lower_bound(sample)


@settings(max_examples=30, deadline=None)
@given(differences, st.randoms(use_true_random=False))
def test_one_look_does_not_depend_on_order_and_alarms_are_wider(values: list[float], random: Random) -> None:
    sample = Sample.of(values)
    shuffled = list(values)
    random.shuffle(shuffled)
    assert lower_bound(Sample.of(shuffled)) == lower_bound(sample)
    assert -1.0 <= lower_bound(sample) <= upper_bound(sample) <= 1.0
    assert lower_bound(sample, 100.0) <= lower_bound(sample)
    assert upper_bound(sample, 100.0) >= upper_bound(sample)


def test_running_best_keeps_the_tightest_ends_and_flags_a_crossing() -> None:
    early = Bounds().after(Sample.of([1.0] * 100), alarm_at=60.0)
    later = early.after(Sample.of([1.0] * 100 + [-1.0] * 900), alarm_at=60.0)
    assert later.lower == early.lower > later.lower_now
    assert later.upper == later.upper_now
    assert later.inconsistent
    again = later.after(Sample.of([1.0] * 100), alarm_at=60.0)
    assert (again.upper, again.alarm_upper) == (later.upper, later.alarm_upper)


@pytest.mark.parametrize("mean", [0.0, -0.05, 0.3])
def test_the_running_interval_covers_the_true_mean(mean: float) -> None:
    """400 noisy runs, looked at every 50 units. Each side may miss at most 2.5% of the time."""
    rng = np.random.default_rng(int((mean + 1) * 1000))
    runs, low_misses, high_misses = 400, 0, 0
    win, loss = 0.2 + mean / 2, 0.2 - mean / 2
    for _ in range(runs):
        values = rng.choice([1.0, -1.0, 0.0], size=300, p=[win, loss, 1 - win - loss])
        # Only whether the true mean was ever excluded matters, so ask the capital at it directly.
        low_misses += any(
            log_capital(Sample.of(values[:n].tolist()), mean) >= math.log(40) for n in range(50, 301, 50)
        )
        high_misses += any(
            log_capital(Sample.of((-values[:n]).tolist()), -mean) >= math.log(40) for n in range(50, 301, 50)
        )
    limit = 0.025 * runs + 3 * math.sqrt(runs * 0.025 * 0.975)
    assert low_misses <= limit
    assert high_misses <= limit
