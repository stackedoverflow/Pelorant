"""Every row of the decision table and every promotion condition (contracts/gate.md)."""

from types import SimpleNamespace
from typing import Any

import pytest
from assay_evals.gate.config import GateConfig
from assay_evals.gate.interval import Sample, upper_bound
from assay_evals.gate.rules import Interval, LookState, decide, reasons_for

GROUP = [{"group": "g", "margin_bp": 500}]


def wins(h: SimpleNamespace, n: int = 100, **q: Any) -> list[Any]:
    return [h.Q(0.0, 1.0, **q)] * n


def test_a_clear_gain_is_promoted_at_the_first_look(helpers: SimpleNamespace) -> None:
    result = helpers.decide(wins(helpers, 250))
    assert (result.look.decision, result.look.look, result.look.units) == ("promote", 1, 100)
    assert result.gate.units.counts.units_waiting == 150
    assert "units_needed" not in result.record()["decision"]


def test_looks_happen_every_look_every_units_and_at_the_end(helpers: SimpleNamespace) -> None:
    result = helpers.decide([helpers.TIE_RIGHT] * 250)
    assert [(look.look, look.units, look.end) for look in result.gate.looks] == [
        (1, 100, False),
        (2, 200, False),
        (3, 250, True),
    ]
    assert [look.decision for look in result.gate.looks] == ["hold", "hold", "inconclusive"]


def test_an_end_that_falls_on_a_scheduled_look_is_one_look(helpers: SimpleNamespace) -> None:
    result = helpers.decide([helpers.TIE_RIGHT] * 200)
    assert [(look.units, look.end, look.decision) for look in result.gate.looks] == [
        (100, False, "hold"),
        (200, True, "inconclusive"),
    ]


def test_the_maximum_sample_stops_the_run(helpers: SimpleNamespace) -> None:
    result = helpers.decide([helpers.TIE_RIGHT] * 400, max_units=150)
    assert (result.look.decision, result.look.units) == ("inconclusive", 150)
    assert result.reason("max_sample").met
    assert result.reason("max_sample").line == 150
    assert result.gate.units.counts.units_waiting == 250


def test_a_running_test_set_is_held_not_called_inconclusive(helpers: SimpleNamespace) -> None:
    units = [helpers.TIE_RIGHT] * 200 + [helpers.Q(1.0, None)] + [helpers.TIE_RIGHT] * 10
    result = helpers.decide(units, state="running")
    assert (result.look.decision, result.look.units, result.look.end) == ("hold", 200, False)
    assert not result.reason("max_sample").met


def test_before_the_first_look_a_running_report_only_rolls_back_for_a_hard_check(
    helpers: SimpleNamespace,
) -> None:
    # One missing result at position 50 keeps the run short of its first look and of its end.
    units = [*wins(helpers, 50), helpers.Q(1.0, None), *wins(helpers, 80)]
    held = helpers.decide(units, state="running", min_units=0)
    assert (held.look.decision, held.look.look, held.look.units, held.gate.looks) == ("hold", 0, 50, [])
    failed = helpers.decide(units, state="running", hard_checks={"leaks": "fail"})
    assert failed.look.decision == "roll_back"
    assert len(failed.record()["looks"]) == 1


@pytest.mark.parametrize(
    ("state", "expected"), [("pass", "promote"), ("not_run", "inconclusive"), ("fail", "roll_back")]
)
def test_hard_checks(helpers: SimpleNamespace, state: str, expected: str) -> None:
    result = helpers.decide(wins(helpers, 150), hard_checks_required=["leaks"], hard_checks={"leaks": state})
    assert result.look.decision == expected
    reason = result.reason("hard_check", "leaks")
    assert (reason.met, reason.value) == (state == "pass", state)


def test_a_hard_check_that_was_never_reported_counts_as_not_run(helpers: SimpleNamespace) -> None:
    result = helpers.decide(wins(helpers, 150), hard_checks_required=["deletion"])
    assert result.look.decision == "inconclusive"
    reason = result.reason("hard_check", "deletion")
    assert (reason.met, reason.value) == (False, "not_run")


def test_min_units_delays_promotion_to_the_first_look_that_has_them(helpers: SimpleNamespace) -> None:
    result = helpers.decide(wins(helpers, 500), min_units=300)
    assert (result.look.decision, result.look.units) == ("promote", 300)
    early = result.gate.looks[1]
    assert early.units == 200
    assert [r.met for r in early.reasons if r.code == "min_units"] == [False]


@pytest.mark.parametrize(("members", "expected"), [(29, "inconclusive"), (30, "promote")])
def test_a_critical_group_needs_thirty_questions(
    helpers: SimpleNamespace, members: int, expected: str
) -> None:
    # The group's own interval is above its line either way; only its size differs.
    units = wins(helpers, members, groups=("g",)) + wins(helpers, 120 - members)
    result = helpers.decide(units, critical_groups=GROUP, max_units=120)
    assert result.interval("group", "g").lower > -0.05
    assert result.reason("group_size", "g").value == members
    assert result.look.decision == expected


def test_group_size_counts_questions_not_units(helpers: SimpleNamespace) -> None:
    pair = [helpers.Q(0.0, 1.0, groups=("g",))] * 3
    result = helpers.decide([pair] * 10 + wins(helpers, 90), critical_groups=GROUP)
    assert result.reason("group_size", "g").value == 30
    assert result.interval("group", "g").units == 10


def test_a_critical_group_with_no_units_never_passes(helpers: SimpleNamespace) -> None:
    result = helpers.decide(wins(helpers, 200), critical_groups=GROUP)
    group = result.interval("group", "g")
    assert (group.units, group.lower, group.upper) == (0, -1.0, 1.0)
    assert result.look.decision == "inconclusive"
    row = next(r for r in result.record()["rows"] if r["group"] == "g")
    assert (row["state"], row["lower"], row["live"]) == ("too_few", None, None)


def test_a_harmed_critical_group_rolls_back_even_when_the_average_improves(helpers: SimpleNamespace) -> None:
    units = []
    for _ in range(100):
        units += [helpers.Q(1.0, 0.0, ("g",)), helpers.Q(0.0, 1.0), helpers.Q(0.0, 1.0)]
    result = helpers.decide(units, critical_groups=GROUP, look_every=300)
    assert result.look.decision == "roll_back"
    assert result.reason("alarm_group", "g").met
    assert result.reason("primary_above_line").met
    assert not result.reason("alarm_primary").met


def test_a_group_that_is_not_critical_cannot_block_or_roll_back(helpers: SimpleNamespace) -> None:
    units = []
    for _ in range(100):
        units += [helpers.Q(1.0, 0.0, ("g",)), helpers.Q(0.0, 1.0), helpers.Q(0.0, 1.0)]
    result = helpers.decide(units, look_every=300)
    assert result.look.decision == "promote"
    group = result.interval("group", "g")
    assert (group.alarm_upper, group.line, group.critical) == (None, None, False)


def split_alarm(helpers: SimpleNamespace) -> list[Any]:
    """A loss whose 95% interval is already below 0 while the stricter alarm bound is not."""
    for total in range(100, 140):
        for losses in range(5, 40):
            sample = Sample.of([-1.0] * losses + [0.0] * (total - losses))
            if upper_bound(sample) < 0 <= upper_bound(sample, 60.0):
                return [helpers.LOSS] * losses + [helpers.TIE_RIGHT] * (total - losses)
    raise AssertionError("no such split")


def test_alarms_are_tested_at_twenty_times_k(helpers: SimpleNamespace) -> None:
    units = split_alarm(helpers)
    # One critical group makes K = 3, so the alarm bound is stricter than the 95% interval (K = 2 is not).
    result = helpers.decide(units, look_every=len(units), critical_groups=GROUP)
    primary = result.interval("primary")
    assert primary.upper < 0 <= primary.alarm_upper
    assert result.look.decision == "inconclusive"
    assert not result.reason("alarm_primary").met
    assert result.reason("alarm_primary").value == primary.alarm_upper
    assert result.record()["thresholds"] == {"reject_at": 40.0, "alarms": 3, "alarm_reject_at": 60.0}


def test_each_critical_group_adds_an_alarm(helpers: SimpleNamespace) -> None:
    result = helpers.decide(
        [helpers.TIE_RIGHT] * 100,
        critical_groups=[{"group": "a", "margin_bp": 0}, {"group": "b", "margin_bp": 0}],
    )
    assert result.gate.alarm_at == 80.0
    assert result.record()["thresholds"]["alarms"] == 4


def test_a_clear_loss_rolls_back(helpers: SimpleNamespace) -> None:
    result = helpers.decide([helpers.LOSS] * 100)
    assert result.look.decision == "roll_back"
    assert result.reason("alarm_primary").met


def test_no_worse_mode_promotes_ties_and_improve_mode_does_not(helpers: SimpleNamespace) -> None:
    ties = [helpers.TIE_RIGHT] * 300
    assert helpers.decide(ties, mode="no_worse").look.decision == "promote"
    assert helpers.decide(ties, mode="improve").look.decision == "inconclusive"


def test_no_worse_mode_alarms_at_the_margin_not_at_zero(helpers: SimpleNamespace) -> None:
    units = [helpers.LOSS] * 12 + [helpers.TIE_RIGHT] * 188
    assert helpers.decide(units, mode="improve", look_every=200).look.decision == "roll_back"
    lenient = helpers.decide(units, mode="no_worse", margin_bp=2000, look_every=200)
    assert lenient.look.decision != "roll_back"
    assert lenient.reason("alarm_primary").line == -0.2


def test_latency_alarm_counts_answers_over_budget(helpers: SimpleNamespace) -> None:
    slow = helpers.Q(0.0, 1.0, ms=(1000, 1001))
    result = helpers.decide([slow] * 100)
    assert result.reason("alarm_latency").met
    assert result.look.decision == "roll_back"
    # Exactly on the budget is within it.
    assert helpers.decide([helpers.Q(0.0, 1.0, ms=(1000, 1000))] * 100).look.decision == "promote"


@pytest.mark.parametrize(("live", "candidate"), [(0.0, 1.0), (1.0, 0.0)])
def test_unaccepted_questions_hold_whatever_the_numbers_say(
    helpers: SimpleNamespace, live: float, candidate: float
) -> None:
    units = [helpers.Q(live, candidate)] * 99 + [helpers.Q(live, candidate, accepted=False)]
    result = helpers.decide(units)
    assert result.look.decision == "hold"
    assert result.reason("questions_accepted").value == "unaccepted_questions"
    assert result.record()["counts"]["questions_unaccepted"] == 1


@pytest.mark.parametrize("candidate", [1.0, 0.0])
def test_an_incomplete_run_can_neither_promote_nor_roll_back(
    helpers: SimpleNamespace, candidate: float
) -> None:
    units = [helpers.Q(1.0 - candidate, candidate)] * 300
    result = helpers.decide(units, state="incomplete", hard_checks={"leaks": "fail"})
    assert {look.decision for look in result.gate.looks} == {"hold"}
    assert not result.reason("run_complete").met


def test_an_incomplete_run_does_not_jump_over_a_missing_unit(helpers: SimpleNamespace) -> None:
    units = [helpers.TIE_RIGHT] * 40 + [helpers.Q(1.0, None)] + [helpers.LOSS] * 60
    result = helpers.decide(units, state="incomplete")
    assert result.look.units == 40


def test_crossed_ends_are_reported_as_inconsistent_and_hold(helpers: SimpleNamespace) -> None:
    units = [helpers.WIN] * 100 + [helpers.LOSS] * 900
    result = helpers.decide(units, min_units=2000)
    last = result.gate.looks[-1]
    assert [r.met for r in last.reasons if r.code == "interval_consistent"] == [False]
    # The candidate ends far behind, but ends that cross can't be trusted to roll it back.
    assert result.look.decision == "hold"
    assert result.interval("primary").alarm_upper < 0
    crossed = next(look for look in result.gate.looks if any(i.inconsistent for i in look.intervals))
    assert crossed.decision == "hold"


def test_a_final_decision_ignores_later_results(helpers: SimpleNamespace) -> None:
    result = helpers.decide([helpers.WIN] * 100 + [helpers.LOSS] * 900)
    assert (result.look.decision, result.look.units) == ("promote", 100)
    assert result.record()["counts"]["units_waiting"] == 900


def test_a_critical_group_below_its_margin_blocks_promotion_without_an_alarm(
    helpers: SimpleNamespace,
) -> None:
    units = wins(helpers, 160) + [helpers.Q(1.0, 1.0, groups=("g",))] * 40
    result = helpers.decide(units, critical_groups=GROUP, look_every=200)
    assert result.reason("primary_above_line").met
    assert result.reason("group_size", "g").met
    assert not result.reason("group_above_line", "g").met
    assert not result.reason("alarm_group", "g").met
    assert result.look.decision == "inconclusive"


def test_a_failed_hard_check_outranks_unaccepted_questions(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(0.0, 1.0, accepted=False)] * 100
    result = helpers.decide(units, hard_checks={"leaks": "fail"})
    assert result.look.decision == "roll_back"
    assert result.reason("hard_check", "leaks").value == "fail"


@pytest.mark.parametrize(
    ("lower", "alarm_upper", "expected"),
    [(0.0, 0.0, "hold"), (1e-12, 0.5, "promote"), (-0.5, -1e-12, "roll_back")],
)
def test_both_lines_are_strict(
    helpers: SimpleNamespace, lower: float, alarm_upper: float, expected: str
) -> None:
    primary = Interval("primary", None, False, 200, 200, 0.0, lower, 0.5, lower, 0.5, alarm_upper, 0.0, 0.0)
    latency = Interval("latency", None, False, 200, 200, 0.0, -0.1, 0.1, -0.1, 0.1, 0.1, None, -0.05)
    state = LookState([primary, latency], {}, "code", 0, "complete", False, 1000)
    reasons = reasons_for(GateConfig.model_validate(helpers.config()), state)
    assert decide(reasons, end=False) == expected


def test_latency_alarms_only_past_its_own_margin(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(0.0, 1.0, ms=(100, 2000))] * 20 + [helpers.Q(0.0, 1.0)] * 80
    strict = helpers.decide(units)
    assert strict.reason("alarm_latency").line == -0.05
    assert strict.look.decision == "roll_back"
    lenient = helpers.decide(units, latency_margin_bp=3000)
    assert lenient.reason("alarm_latency").line == -0.3
    assert lenient.look.decision == "promote"
    # A slowdown inside the margin does not fire, even though it is clearly below zero.
    slight = helpers.decide(
        [helpers.Q(0.0, 1.0, ms=(100, 2000))] * 3 + [helpers.Q(0.0, 1.0)] * 97, latency_margin_bp=2000
    )
    assert not slight.reason("alarm_latency").met
