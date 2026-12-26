"""The reasons and the decision table of contracts/gate.md, as pure functions of one look."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pelorant_evals.gate.config import GateConfig
from pelorant_evals.gate.inputs import CheckState, RunState

Decision = Literal["promote", "roll_back", "hold", "inconclusive"]
Series = Literal["primary", "group", "latency"]

GROUP_QUESTIONS = 30
"""A critical group with fewer questions than this can never pass."""


def clip(value: float) -> float:
    return max(-1.0, min(1.0, value))


@dataclass(frozen=True, slots=True)
class Reason:
    """One condition of one look. For alarms `met` means it fired; for `max_sample`, reached."""

    code: str
    met: bool
    value: float | str | None = None
    line: float | None = None
    group: str | None = None


@dataclass(frozen=True, slots=True)
class Interval:
    """One series at one look, in the metric's own units: above 0 favours the candidate.

    The bounds are unclipped; a judge's corrected bounds can lie outside [-1, 1].
    """

    series: Series
    group: str | None
    units: int
    questions: int
    mean: float | None
    lower: float
    upper: float
    alarm_upper: float
    line: float
    """Promotion needs `lower` above this; an alarm fires when `alarm_upper` is below it."""
    crossed: bool


@dataclass(frozen=True, slots=True)
class LookState:
    intervals: Sequence[Interval]
    hard_checks: Mapping[str, CheckState]
    scored_by: Literal["code", "judge"]
    may_gate: bool
    """Whether the primary metric may promote or raise an alarm (promotion condition 5)."""
    unaccepted: int
    run_state: RunState
    units: int
    limit_reached: bool


def reasons_for(config: GateConfig, state: LookState) -> list[Reason]:
    primary = next(i for i in state.intervals if i.series == "primary")
    latency = next(i for i in state.intervals if i.series == "latency")
    critical = [i for i in state.intervals if i.series == "group"]

    # Decisions compare the values before clipping; the record shows them clipped.
    def above(code: str, i: Interval) -> Reason:
        return Reason(code, i.lower > i.line, clip(i.lower), i.line, i.group)

    def alarm(code: str, i: Interval, may_fire: bool) -> Reason:
        return Reason(code, may_fire and i.alarm_upper < i.line, clip(i.alarm_upper), i.line, i.group)

    reasons = [above("primary_above_line", primary)]
    for i in critical:
        size = Reason("group_size", i.questions >= GROUP_QUESTIONS, i.questions, GROUP_QUESTIONS, i.group)
        reasons += [above("group_above_line", i), size]
    reasons.append(Reason("min_units", state.units >= config.min_units, state.units, config.min_units))
    # A check the configuration did not ask for still counts.
    unlisted = sorted(set(state.hard_checks) - set(config.hard_checks))
    for check in [*config.hard_checks, *unlisted]:
        result = state.hard_checks.get(check, "not_run")
        reasons.append(Reason("hard_check", result == "pass", result, None, check))
    reasons.append(Reason("metric_calibrated", state.may_gate, state.scored_by))
    reasons.append(Reason("questions_accepted", state.unaccepted == 0, state.unaccepted, 0))
    reasons.append(alarm("alarm_primary", primary, state.may_gate))
    reasons += [alarm("alarm_group", i, state.may_gate) for i in critical]
    reasons.append(alarm("alarm_latency", latency, True))
    reasons.append(Reason("max_sample", state.limit_reached, state.units, config.max_units))
    reasons.append(Reason("run_complete", state.run_state != "incomplete"))
    reasons.append(Reason("interval_consistent", not any(i.crossed for i in [primary, *critical])))
    return reasons


PROMOTION = frozenset(
    {
        "primary_above_line",
        "group_above_line",
        "group_size",
        "min_units",
        "hard_check",
        "metric_calibrated",
        "questions_accepted",
        "interval_consistent",
    }
)


def table(reasons: Sequence[Reason], limit_reached: bool) -> Decision:
    """The first match wins."""
    unmet = {r.code for r in reasons if not r.met}
    if any(r.code == "hard_check" and r.value == "fail" for r in reasons):
        return "roll_back"
    if unmet & {"run_complete", "questions_accepted"}:
        return "hold"
    if any(r.met for r in reasons if r.code.startswith("alarm_")):
        return "roll_back"
    if not unmet & PROMOTION:
        return "promote"
    return "inconclusive" if limit_reached else "hold"
