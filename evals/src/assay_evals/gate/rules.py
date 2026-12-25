"""The decision table of contracts/gate.md, as a pure function of one look."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from assay_evals.gate.config import GateConfig

Decision = Literal["promote", "roll_back", "hold", "inconclusive"]

GROUP_QUESTIONS = 30
"""A critical group with fewer questions than this can never pass."""


@dataclass(frozen=True, slots=True)
class Reason:
    """One condition of one look. For alarms, `met` means the alarm fired."""

    code: str
    met: bool
    value: float | str | None = None
    line: float | None = None
    group: str | None = None


@dataclass(frozen=True, slots=True)
class Interval:
    """One quantity at one look, on the metric's own scale: above 0 favours the candidate."""

    scope: Literal["primary", "latency", "group"]
    group: str | None
    critical: bool
    units: int
    questions: int
    mean: float | None
    lower_now: float
    upper_now: float
    lower: float
    upper: float
    alarm_upper: float | None
    line: float | None
    """Promotion needs `lower` above this."""
    alarm_line: float | None
    """An alarm fires when `alarm_upper` is below this."""

    @property
    def inconsistent(self) -> bool:
        return self.lower > self.upper


@dataclass(frozen=True, slots=True)
class LookState:
    intervals: Sequence[Interval]
    hard_checks: Mapping[str, str]
    calibration: Literal["code", "judge_labelled", "judge_unlabelled", "judge_same_family"]
    unaccepted: int
    run_state: Literal["running", "complete", "incomplete"]
    end: bool
    planned_units: int


def reasons_for(config: GateConfig, state: LookState) -> list[Reason]:
    primary = next(i for i in state.intervals if i.scope == "primary")
    latency = next(i for i in state.intervals if i.scope == "latency")
    by_group = {i.group: i for i in state.intervals if i.scope == "group"}
    critical = [by_group[g.group] for g in config.critical_groups]
    # A judge from the answer model's family is shown but never gates, in either direction.
    judged_may_gate = state.calibration != "judge_same_family"

    def above(code: str, i: Interval) -> Reason:
        return Reason(code, i.line is not None and i.lower > i.line, i.lower, i.line, i.group)

    def alarm(code: str, i: Interval, may_fire: bool) -> Reason:
        fired = (
            may_fire
            and i.alarm_upper is not None
            and i.alarm_line is not None
            and i.alarm_upper < i.alarm_line
        )
        return Reason(code, fired, i.alarm_upper, i.alarm_line, i.group)

    reasons = [above("primary_above_line", primary)]
    reasons += [above("group_above_line", i) for i in critical]
    reasons += [
        Reason("group_size", i.questions >= GROUP_QUESTIONS, i.questions, GROUP_QUESTIONS, i.group)
        for i in critical
    ]
    reasons.append(Reason("min_units", primary.units >= config.min_units, primary.units, config.min_units))
    # A failed check counts even if the configuration did not ask for it.
    failed = [c for c, s in state.hard_checks.items() if s == "fail" and c not in config.hard_checks]
    for check in [*config.hard_checks, *sorted(failed)]:
        result = state.hard_checks.get(check, "not_run")
        reasons.append(Reason("hard_check", result == "pass", result, None, check))
    reasons.append(
        Reason("metric_calibrated", state.calibration in ("code", "judge_labelled"), state.calibration)
    )
    reasons.append(
        Reason(
            "questions_accepted",
            state.unaccepted == 0,
            "unaccepted_questions" if state.unaccepted else 0,
            0,
        )
    )
    reasons.append(alarm("alarm_primary", primary, judged_may_gate))
    reasons += [alarm("alarm_group", i, judged_may_gate) for i in critical]
    reasons.append(alarm("alarm_latency", latency, True))
    planned = min(config.max_units, state.planned_units)
    reasons.append(Reason("max_sample", state.end, primary.units, planned))
    reasons.append(Reason("run_complete", state.run_state != "incomplete", state.run_state))
    crossed = [i.group or i.scope for i in state.intervals if i.inconsistent and _gates(i)]
    reasons.append(
        Reason("interval_consistent", not crossed, "inconsistent: " + ", ".join(crossed) if crossed else None)
    )
    return reasons


def _gates(interval: Interval) -> bool:
    return interval.scope != "group" or interval.critical


PROMOTION = (
    "primary_above_line",
    "group_above_line",
    "group_size",
    "min_units",
    "hard_check",
    "metric_calibrated",
    "questions_accepted",
)


def decide(reasons: Sequence[Reason], end: bool) -> Decision:
    """The first match wins."""
    unmet = {r.code for r in reasons if not r.met}
    # A run cut short by an outage or the spending limit can't promote or roll back.
    if "run_complete" in unmet:
        return "hold"
    if any(r.code == "hard_check" and r.value == "fail" for r in reasons):
        return "roll_back"
    # Unaccepted questions mean hold "whatever the numbers say", so this is ahead of the alarms.
    if "questions_accepted" in unmet or "interval_consistent" in unmet:
        return "hold"
    if any(r.met for r in reasons if r.code.startswith("alarm_")):
        return "roll_back"
    if not unmet.intersection(PROMOTION):
        return "promote"
    return "inconclusive" if end else "hold"
