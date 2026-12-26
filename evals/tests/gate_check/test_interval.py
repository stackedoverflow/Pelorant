import json
import math
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pelorant_evals.gate_check import BETS, interval, is_labelled, log_capital, unit_order

GOLDEN = Path(__file__).resolve().parents[3] / "contracts" / "golden"
GATE = json.loads((GOLDEN / "gate.json").read_text())
ORDER = json.loads((GOLDEN / "order.json").read_text())

values = st.sampled_from([-1.0, -0.5, 0.0, 0.5, 1.0]) | st.floats(-1, 1)


def near(expected: float) -> object:
    return pytest.approx(expected, rel=0, abs=1e-9)


def test_bets_match() -> None:
    assert list(BETS) == pytest.approx(GATE["bets"], rel=1e-14)


@pytest.mark.parametrize("case", GATE["fixed"], ids=lambda c: c["name"])
def test_fixed_vectors(case: dict[str, Any]) -> None:
    ds = case["differences"]
    for m, capital in case["capital"].items():
        assert math.exp(log_capital(ds, float(m))) == pytest.approx(capital, rel=1e-9)
    assert interval(ds, GATE["reject_at"]) == (near(case["lower"]), near(case["upper"]))
    for k, upper in case["alarm_upper"].items():
        assert interval(ds, 20 * int(k))[1] == near(upper)


def test_running_vectors() -> None:
    low, high = -1.0, 1.0
    for look in GATE["running"]["looks"]:
        lower, upper = interval(GATE["running"]["differences"][: look["n"]])
        low, high = max(low, lower), min(high, upper)
        assert (lower, upper) == (near(look["lower_now"]), near(look["upper_now"]))
        assert (low, high) == (near(look["lower"]), near(look["upper"]))


@pytest.mark.parametrize("case", ORDER, ids=lambda c: str(c["seed"]))
def test_order_vectors(case: dict[str, Any]) -> None:
    assert unit_order(case["seed"], case["units"]) == case["order"]
    for unit, bucket in case["label_bucket"].items():
        # Chosen exactly when the bucket is below the share, so both neighbours pin the value.
        assert is_labelled(case["seed"], unit, bucket + 1)
        assert not is_labelled(case["seed"], unit, bucket)


@settings(max_examples=30, deadline=None)
@given(st.lists(values, max_size=25), st.sampled_from([40, 60, 100, 600]))
def test_fast_mode_matches_the_decimal_reference(ds: list[float], threshold: int) -> None:
    fast, slow = interval(ds, threshold), interval(ds, threshold, exact=True)
    assert fast == (near(slow[0]), near(slow[1]))


@settings(max_examples=60, deadline=None)
@given(st.lists(values, max_size=60))
def test_interval_properties(ds: list[float]) -> None:
    lower, upper = interval(ds)
    assert -1 <= lower <= 1
    assert -1 <= upper <= 1
    assert interval([-d for d in ds]) == (-upper, -lower)
    assert interval(list(reversed(ds))) == (lower, upper)
    stricter = interval(ds, 100)
    assert stricter[0] <= lower
    assert stricter[1] >= upper
    if lower > -1 + 1e-6:
        assert log_capital(ds, lower - 1e-7) >= math.log(40) >= log_capital(ds, lower + 1e-7)


@settings(max_examples=40, deadline=None)
@given(st.lists(values, min_size=1, max_size=40), st.floats(-0.99, 0.98), st.floats(0, 0.01))
def test_capital_falls_as_m_rises(ds: list[float], m: float, step: float) -> None:
    assert log_capital(ds, m + step) <= log_capital(ds, m) + 1e-9


def test_long_runs_do_not_overflow() -> None:
    ds = [1.0] * 20000
    assert log_capital(ds, -0.5) > 10_000
    assert 0.99 < interval(ds)[0] < 1


def test_extremes() -> None:
    assert interval([]) == (-1.0, 1.0)
    assert interval([-1.0] * 50)[0] == -1.0
    assert interval([1.0] * 50)[1] == 1.0
    # Just above -1 is where 1 + m almost vanishes.
    assert math.isfinite(log_capital([-1.0, 1.0], -1 + 1e-15))


@pytest.mark.parametrize("bad", [1.0000001, -2.0, math.nan, math.inf])
def test_rejects_values_outside_the_range(bad: float) -> None:
    with pytest.raises(ValueError, match="between -1 and 1"):
        interval([bad])
