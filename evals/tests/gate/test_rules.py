"""Every row of the decision table and every promotion condition (contracts/gate.md)."""

from types import SimpleNamespace
from typing import Any

import pytest
from pelorant_evals.gate.config import GateConfig
from pelorant_evals.gate.interval import Sample, upper_bound
from pelorant_evals.gate.rules import Interval, LookState, reasons_for, table

GROUP = [{"group": "g", "margin_bp": 500}]


def wins(h: SimpleNamespace, n: int = 100, **q: Any) -> list[Any]:
    return [h.Q(0.0, 1.0, **q)] * n


def test_a_clear_gain_is_promoted_at_the_first_look(helpers: SimpleNamespace) -> None:
    result = helpers.run(wins(helpers, 250))
    assert result.outcome == ("promote", 1, 100)
    assert len(result.record["looks"]) == 1
    assert "units_needed" not in result.record


def test_looks_happen_every_look_every_units_and_at_the_end(helpers: SimpleNamespace) -> None:
    looks = helpers.run([helpers.TIE_RIGHT] * 250).record["looks"]
    assert [(k["look"], k["units"], k["decision"]) for k in looks] == [
        (1, 100, "hold"),
        (2, 200, "hold"),
        (3, 250, "inconclusive"),
    ]


def test_an_end_that_falls_on_a_scheduled_look_is_one_look(helpers: SimpleNamespace) -> None:
    looks = helpers.run([helpers.TIE_RIGHT] * 200).record["looks"]
    assert [(k["units"], k["decision"]) for k in looks] == [(100, "hold"), (200, "inconclusive")]


@pytest.mark.parametrize(("state", "decision"), [("complete", "inconclusive"), ("incomplete", "hold")])
def test_the_end_gets_a_look_even_with_no_units_in(
    helpers: SimpleNamespace, state: str, decision: str
) -> None:
    result = helpers.run([helpers.Q(missing=("live", "candidate"))] * 5, state=state)
    assert result.outcome == (decision, 1, 0)
    assert result.interval("primary")["mean"] is None


def test_an_incomplete_run_is_at_its_end(helpers: SimpleNamespace) -> None:
    units = [*[helpers.TIE_RIGHT] * 140, helpers.Q(missing=("candidate",)), *[helpers.TIE_RIGHT] * 9]
    looks = helpers.run(units, state="incomplete").record["looks"]
    assert [(k["units"], k["decision"]) for k in looks] == [(100, "hold"), (140, "hold")]


def test_the_maximum_sample_stops_the_run(helpers: SimpleNamespace) -> None:
    result = helpers.run([helpers.TIE_RIGHT] * 400, max_units=150, state="running")
    assert result.outcome == ("inconclusive", 2, 150)
    reason = result.reason("max_sample")
    assert (reason["met"], reason["value"], reason["line"]) == (True, 150, 150)


def test_a_running_run_has_not_ended_when_every_question_so_far_is_answered(helpers: SimpleNamespace) -> None:
    result = helpers.run([helpers.TIE_RIGHT] * 150, state="running")
    assert result.outcome == ("hold", 1, 100)
    assert not result.reason("max_sample")["met"]


def test_the_end_of_the_test_set_meets_max_sample(helpers: SimpleNamespace) -> None:
    result = helpers.run([helpers.TIE_RIGHT] * 150)
    assert result.outcome == ("inconclusive", 2, 150)
    reason = result.reason("max_sample")
    assert (reason["met"], reason["value"], reason["line"]) == (True, 150, 10_000)


def test_a_running_test_set_blocks_behind_a_missing_result(helpers: SimpleNamespace) -> None:
    units = [*[helpers.TIE_RIGHT] * 140, helpers.Q(missing=("candidate",)), *[helpers.TIE_RIGHT] * 100]
    result = helpers.run(units, state="running")
    assert result.outcome == ("hold", 1, 100)
    assert not result.reason("max_sample")["met"]


def test_a_finished_run_leaves_the_missing_question_out(helpers: SimpleNamespace) -> None:
    units = [*[helpers.TIE_RIGHT] * 140, helpers.Q(missing=("candidate",)), *[helpers.TIE_RIGHT] * 100]
    assert helpers.run(units).outcome == ("inconclusive", 3, 240)


def test_with_no_look_yet_the_reasons_describe_an_empty_gate(helpers: SimpleNamespace) -> None:
    units = [*wins(helpers, 50, accepted=False), helpers.Q(missing=("live",)), *wins(helpers, 80)]
    held = helpers.run(units, state="running", min_units=0)
    assert (held.outcome, held.record["looks"]) == (("hold", 0, 0), [])
    assert held.reason("questions_accepted")["value"] == 0
    assert held.reason("primary_above_line")["value"] == -1.0
    assert held.reason("alarm_latency")["value"] == 1.0
    assert "units_needed" not in held.record


def test_a_failed_hard_check_acts_before_the_first_look(helpers: SimpleNamespace) -> None:
    units = [*wins(helpers, 50), helpers.Q(missing=("live",)), *wins(helpers, 80)]
    failed = helpers.run(units, state="running", hard_checks={"leaks": "fail"})
    assert (failed.outcome, failed.record["looks"]) == (("roll_back", 0, 0), [])


def test_a_failed_hard_check_acts_even_when_incomplete_and_unlisted(helpers: SimpleNamespace) -> None:
    result = helpers.run(
        [helpers.Q(0.0, 1.0, accepted=False)] * 300, state="incomplete", hard_checks={"unlisted": "fail"}
    )
    assert result.outcome == ("roll_back", 1, 100)
    assert result.reason("hard_check", "unlisted") == {
        "code": "hard_check",
        "met": False,
        "value": "fail",
        "line": None,
        "group": "unlisted",
    }


@pytest.mark.parametrize(
    ("state", "expected"), [("pass", "promote"), ("not_run", "inconclusive"), ("fail", "roll_back")]
)
def test_hard_checks(helpers: SimpleNamespace, state: str, expected: str) -> None:
    result = helpers.run(wins(helpers, 150), required=["leaks"], hard_checks={"leaks": state})
    assert result.record["decision"] == expected
    reason = result.reason("hard_check", "leaks")
    assert (reason["met"], reason["value"]) == (state == "pass", state)


def test_a_hard_check_that_was_never_reported_counts_as_not_run(helpers: SimpleNamespace) -> None:
    result = helpers.run(wins(helpers, 150), required=["deletion"])
    assert result.record["decision"] == "inconclusive"
    assert result.reason("hard_check", "deletion")["value"] == "not_run"


def test_min_units_delays_promotion_to_the_first_look_that_has_them(helpers: SimpleNamespace) -> None:
    result = helpers.run(wins(helpers, 500), min_units=300)
    assert result.outcome == ("promote", 3, 300)
    assert result.reason("min_units")["value"] == 300


def test_units_without_the_primary_metric_still_count(helpers: SimpleNamespace) -> None:
    units = [*wins(helpers, 60), *[helpers.Q(None, None)] * 40, *wins(helpers, 60)]
    result = helpers.run(units)
    assert result.outcome == ("promote", 1, 100)
    assert result.interval("primary")["units"] == 60
    assert result.interval("latency")["units"] == 100
    assert result.reason("min_units")["value"] == 100


@pytest.mark.parametrize(("members", "expected"), [(29, "inconclusive"), (30, "promote")])
def test_a_critical_group_needs_thirty_questions(
    helpers: SimpleNamespace, members: int, expected: str
) -> None:
    # The group's own interval is above its line either way; only its size differs.
    units = wins(helpers, members, groups=("g",)) + wins(helpers, 120 - members)
    result = helpers.run(units, critical_groups=GROUP, max_units=120)
    assert result.interval("group", "g")["lower"] > -0.05
    assert result.reason("group_size", "g")["value"] == members
    assert result.record["decision"] == expected


def test_group_size_counts_questions_the_metric_applies_to(helpers: SimpleNamespace) -> None:
    unit = [helpers.Q(0.0, 1.0, ("g",)), helpers.Q(0.0, 1.0, ("g",)), helpers.Q(None, 1.0, ("g",))]
    result = helpers.run([unit] * 10 + wins(helpers, 90), critical_groups=GROUP)
    assert result.reason("group_size", "g")["value"] == 20
    assert result.interval("group", "g")["units"] == 10


def test_a_critical_group_with_no_units_never_passes(helpers: SimpleNamespace) -> None:
    result = helpers.run(wins(helpers, 200), critical_groups=GROUP)
    group = result.interval("group", "g")
    assert (group["units"], group["mean"], group["lower"], group["upper"]) == (0, None, -1.0, 1.0)
    assert result.record["decision"] == "inconclusive"


def test_a_harmed_critical_group_rolls_back_even_when_the_average_improves(
    helpers: SimpleNamespace,
) -> None:
    units = [helpers.Q(1.0, 0.0, ("g",)), helpers.Q(0.0, 1.0), helpers.Q(0.0, 1.0)] * 100
    result = helpers.run(units, critical_groups=GROUP, look_every=300)
    assert result.record["decision"] == "roll_back"
    assert result.reason("alarm_group", "g")["met"]
    assert result.reason("primary_above_line")["met"]
    assert not result.reason("alarm_primary")["met"]


def test_a_group_that_is_not_critical_is_not_the_gates_business(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(1.0, 0.0, ("g",)), helpers.Q(0.0, 1.0), helpers.Q(0.0, 1.0)] * 100
    result = helpers.run(units, look_every=300)
    assert result.record["decision"] == "promote"
    assert [i["series"] for i in result.record["looks"][0]["intervals"]] == ["primary", "latency"]


def test_a_critical_group_below_its_margin_blocks_without_an_alarm(helpers: SimpleNamespace) -> None:
    units = wins(helpers, 160) + [helpers.Q(1.0, 1.0, ("g",))] * 40
    result = helpers.run(units, critical_groups=GROUP, look_every=200)
    assert result.reason("primary_above_line")["met"]
    assert result.reason("group_size", "g")["met"]
    assert not result.reason("group_above_line", "g")["met"]
    assert not result.reason("alarm_group", "g")["met"]
    assert result.record["decision"] == "inconclusive"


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
    result = helpers.run(units, look_every=len(units), critical_groups=GROUP)
    primary = result.interval("primary")
    assert primary["upper"] < 0 <= primary["alarm_upper"]
    assert result.record["decision"] == "inconclusive"
    assert not result.reason("alarm_primary")["met"]
    assert result.reason("alarm_primary")["value"] == primary["alarm_upper"]
    assert helpers.run(units, look_every=len(units)).record["decision"] == "roll_back"


def test_no_worse_mode_promotes_ties_and_improve_mode_does_not(helpers: SimpleNamespace) -> None:
    ties = [helpers.TIE_RIGHT] * 300
    assert helpers.run(ties, mode="no_worse").record["decision"] == "promote"
    assert helpers.run(ties, mode="improve").record["decision"] == "inconclusive"


def test_no_worse_mode_alarms_at_the_margin_not_at_zero(helpers: SimpleNamespace) -> None:
    units = [helpers.LOSS] * 12 + [helpers.TIE_RIGHT] * 188
    assert helpers.run(units, look_every=200).record["decision"] == "roll_back"
    lenient = helpers.run(units, mode="no_worse", margin_bp=2000, look_every=200)
    assert lenient.record["decision"] != "roll_back"
    assert lenient.reason("alarm_primary")["line"] == -0.2


def test_latency_counts_answers_over_budget(helpers: SimpleNamespace) -> None:
    assert helpers.run([helpers.Q(0.0, 1.0, ms=(1000, 1001))] * 100).record["decision"] == "roll_back"
    # At the budget is within it.
    assert helpers.run([helpers.Q(0.0, 1.0, ms=(1000, 1000))] * 100).record["decision"] == "promote"


def test_latency_alarms_only_past_its_own_margin(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(0.0, 1.0, ms=(100, 2000))] * 20 + [helpers.Q(0.0, 1.0)] * 80
    strict = helpers.run(units)
    assert strict.reason("alarm_latency")["line"] == -0.05
    assert strict.record["decision"] == "roll_back"
    lenient = helpers.run(units, latency_margin_bp=3000)
    assert (lenient.reason("alarm_latency")["line"], lenient.record["decision"]) == (-0.3, "promote")


def test_a_failed_answer_is_over_budget_and_an_untimed_pair_is_left_out(helpers: SimpleNamespace) -> None:
    units = [
        helpers.Q(1.0, 1.0, ms=(100, 5), failed=(None, "timeout")),
        helpers.Q(1.0, 1.0, ms=(None, 100)),
        helpers.Q(1.0, 1.0, ms=(None, None), failed=("error", "error")),
    ]
    latency = helpers.run(units).interval("latency")
    assert (latency["units"], latency["mean"]) == (2, -0.5)


@pytest.mark.parametrize(("live", "candidate"), [(0.0, 1.0), (1.0, 0.0)])
def test_unaccepted_questions_hold_whatever_the_numbers_say(
    helpers: SimpleNamespace, live: float, candidate: float
) -> None:
    units = [helpers.Q(live, candidate)] * 99 + [helpers.Q(live, candidate, accepted=False)]
    result = helpers.run(units, max_units=100, state="running")
    assert result.outcome == ("hold", 1, 100)
    assert result.reason("questions_accepted") == {
        "code": "questions_accepted",
        "met": False,
        "value": 1,
        "line": 0,
    }


@pytest.mark.parametrize("candidate", [1.0, 0.0])
def test_an_incomplete_run_can_neither_promote_nor_roll_back(
    helpers: SimpleNamespace, candidate: float
) -> None:
    result = helpers.run([helpers.Q(1.0 - candidate, candidate)] * 300, state="incomplete")
    assert {k["decision"] for k in result.record["looks"]} == {"hold"}
    assert not result.reason("run_complete")["met"]


def test_a_crossed_interval_does_not_stop_an_alarm(helpers: SimpleNamespace) -> None:
    result = helpers.run([helpers.WIN] * 100 + [helpers.LOSS] * 900, min_units=2000)
    crossed = [result.interval("primary", look=i)["crossed"] for i in range(len(result.record["looks"]))]
    assert any(crossed)
    assert result.record["decision"] == "roll_back"
    assert not result.reason("interval_consistent")["met"]


def test_a_final_decision_ends_the_looking(helpers: SimpleNamespace) -> None:
    result = helpers.run([helpers.WIN] * 100 + [helpers.LOSS] * 900)
    assert result.outcome == ("promote", 1, 100)
    assert len(result.record["looks"]) == 1


def look_state(primary: tuple[float, float, bool], latency_crossed: bool = False) -> LookState:
    lower, alarm_upper, crossed = primary
    return LookState(
        intervals=[
            Interval("primary", None, 200, 200, 0.0, lower, 0.5, alarm_upper, 0.0, crossed),
            Interval("latency", None, 200, 200, 0.0, -0.1, 0.1, 0.1, -0.05, latency_crossed),
        ],
        hard_checks={},
        scored_by="code",
        may_gate=True,
        unaccepted=0,
        run_state="complete",
        units=200,
        limit_reached=False,
    )


@pytest.mark.parametrize(
    ("lower", "alarm_upper", "crossed", "expected"),
    [
        (0.0, 0.0, False, "hold"),
        (1e-12, 0.5, False, "promote"),
        (-0.5, -1e-12, False, "roll_back"),
        (0.2, 0.5, True, "hold"),
        (0.2, -0.1, True, "roll_back"),
    ],
)
def test_lines_are_strict_and_crossing_blocks_only_promotion(
    helpers: SimpleNamespace, lower: float, alarm_upper: float, crossed: bool, expected: str
) -> None:
    state = look_state((lower, alarm_upper, crossed))
    reasons = reasons_for(GateConfig.model_validate(helpers.config()), state)
    assert table(reasons, limit_reached=False) == expected


def test_a_crossed_latency_interval_blocks_nothing(helpers: SimpleNamespace) -> None:
    state = look_state((0.2, 0.5, False), latency_crossed=True)
    reasons = reasons_for(GateConfig.model_validate(helpers.config()), state)
    assert table(reasons, limit_reached=False) == "promote"


def test_decisions_compare_before_clipping_and_the_record_shows_clipped(helpers: SimpleNamespace) -> None:
    config = GateConfig.model_validate(helpers.config(mode="no_worse", margin_bp=10_000))
    state = look_state((0.2, -3.0, False))
    primary = Interval("primary", None, 200, 200, 0.0, -1.5, 2.0, -1.2, -1.0, False)
    state = LookState([primary, state.intervals[1]], {}, "judge", True, 0, "complete", 200, False)
    reasons = reasons_for(config, state)
    first = reasons[0]
    # Unclipped -1.5 is below the line of -1; the clipped value shown is -1.
    assert (first.met, first.value) == (False, -1.0)
    assert [r.met for r in reasons if r.code == "alarm_primary"] == [True]
