"""The decision engine: feeds units in order, looks on schedule, and stops at a final decision."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from assay_evals.gate.config import GateConfig
from assay_evals.gate.estimate import units_needed
from assay_evals.gate.inputs import HardCheck, HumanScore, Judge, Question, Result, RunInput
from assay_evals.gate.interval import ALARM_FACTOR, Bounds, Sample
from assay_evals.gate.metrics import metric
from assay_evals.gate.rules import Decision, Interval, LookState, Reason, decide, reasons_for
from assay_evals.gate.units import Delta, Unit, Units

RunState = Literal["running", "complete", "incomplete"]
FINAL: tuple[Decision, ...] = ("promote", "roll_back", "inconclusive")
_Key = tuple[str, str | None]


@dataclass(frozen=True, slots=True)
class Look:
    look: int
    """1 for the first scheduled look. 0 marks a status report before any look was due."""
    units: int
    questions: int
    end: bool
    decision: Decision
    reasons: list[Reason]
    intervals: list[Interval]
    units_needed: int | None


class Gate:
    def __init__(
        self,
        config: GateConfig,
        questions: Sequence[Question],
        *,
        state: RunState = "running",
        judge: Judge | None = None,
        hard_checks: Sequence[HardCheck] = (),
    ) -> None:
        self.config = config
        self.metric = metric(config.primary_metric)
        self.units = Units(config, self.metric, questions, judge)
        self.state: RunState = state
        self.hard_checks = {check.check: check.state for check in hard_checks}
        if len(self.hard_checks) != len(hard_checks):
            raise ValueError("A hard check is reported twice.")
        self.entered: list[Unit] = []
        self.looks: list[Look] = []
        self.margins = {g.group: g.margin_bp / 10_000 for g in config.critical_groups}
        self.alarm_at = ALARM_FACTOR * (2 + len(self.margins))
        self._bounds: dict[_Key, Bounds] = {}

    @property
    def final(self) -> Look | None:
        last = self.looks[-1] if self.looks else None
        return last if last is not None and last.decision in FINAL else None

    def add_result(self, result: Result, latency_ms: int | None) -> None:
        self.units.add_result(result, latency_ms)
        self.advance()

    def add_human(self, label: HumanScore) -> None:
        self.units.add_human(label)
        self.advance()

    def _full(self) -> bool:
        return len(self.entered) >= self.config.max_units

    def _at_end(self) -> bool:
        return self._full() or self.units.cursor >= len(self.units.order)

    def advance(self, finished: bool = False) -> None:
        """Take every unit whose turn has come, looking every `look_every` units."""
        # After an outage, results that arrived early must not jump the units still missing.
        finished = finished and self.state == "complete"
        while self.final is None and not self._full():
            unit = self.units.take(finished)
            if unit is None:
                return
            self.entered.append(unit)
            if len(self.entered) % self.config.look_every == 0 or self._full():
                self._look(self._at_end())

    def finish(self, state: RunState) -> Look:
        """No more results will come, or `state` is still "running" and this is a status report."""
        self.state = state
        self.advance(finished=True)
        if self.final is not None:
            return self.final
        count = len(self.entered)
        # An outage ends the looking; a test set ends it only once every unit has been taken.
        if state == "incomplete" or self._at_end():
            if self.looks and self.looks[-1].units == count:
                # The same data as the last look, now known to be the end of it.
                self.looks.pop()
            self._look(self._at_end())
        elif not self.looks:
            return self._evaluate(0, False, commit=False)
        return self.looks[-1]

    def _look(self, end: bool) -> None:
        self.looks.append(self._evaluate(len(self.looks) + 1, end, commit=True))

    def _interval(
        self,
        scope: Literal["primary", "latency", "group"],
        group: str | None,
        deltas: list[Delta],
        commit: bool,
    ) -> Interval:
        critical = group in self.margins
        alarmed = scope != "group" or critical
        scale = 1.0 if scope == "latency" else self.units.scale
        margin: float | None
        line: float | None
        alarm_line: float | None
        if scope == "latency":
            margin = self.config.latency_margin_bp / 10_000
            line, alarm_line = None, -margin
        elif scope == "primary":
            margin = self.config.margin_bp / 10_000
            line = 0.0 if self.config.mode == "improve" else -margin
            alarm_line = line
        else:
            margin = self.margins.get(group or "")
            line = alarm_line = None if margin is None else -margin

        previous = self._bounds.get((scope, group), Bounds())
        sample = Sample.of([d.difference for d in deltas])
        bounds = previous.after(sample, self.alarm_at if alarmed else None)
        if commit:
            self._bounds[(scope, group)] = bounds
        mean = math.fsum(d.difference for d in deltas) / len(deltas) * scale if deltas else None
        return Interval(
            scope=scope,
            group=group,
            critical=critical,
            units=len(deltas),
            questions=sum(d.questions for d in deltas),
            mean=mean,
            lower_now=bounds.lower_now * scale,
            upper_now=bounds.upper_now * scale,
            lower=bounds.lower * scale,
            upper=bounds.upper * scale,
            alarm_upper=bounds.alarm_upper * scale if alarmed else None,
            line=line,
            alarm_line=alarm_line,
        )

    def deltas(self, scope: str, group: str | None = None) -> list[Delta]:
        if scope == "primary":
            return [u.primary for u in self.entered if u.primary is not None]
        if scope == "latency":
            return [u.latency for u in self.entered if u.latency is not None]
        return [u.groups[group] for u in self.entered if group in u.groups]

    def _evaluate(self, number: int, end: bool, *, commit: bool) -> Look:
        names = sorted({*self.units.groups, *self.margins})
        intervals = [
            self._interval("primary", None, self.deltas("primary"), commit),
            self._interval("latency", None, self.deltas("latency"), commit),
            *(self._interval("group", g, self.deltas("group", g), commit) for g in names),
        ]
        primary = intervals[0]
        state = LookState(
            intervals=intervals,
            hard_checks=self.hard_checks,
            calibration=self.units.calibration,
            unaccepted=sum(u.unaccepted for u in self.entered),
            run_state=self.state,
            end=end,
            planned_units=len(self.units.order),
        )
        reasons = reasons_for(self.config, state)
        decision = decide(reasons, end)
        # Before the first scheduled look, only a failed hard check can decide anything.
        if not commit and decision != "roll_back":
            decision = "hold"
        needed = None
        if decision in ("hold", "inconclusive") and primary.line is not None:
            needed = units_needed(
                [d.difference for d in self.deltas("primary")], primary.line / self.units.scale
            )
        return Look(
            look=number,
            units=len(self.entered),
            questions=sum(len(u.questions) for u in self.entered),
            end=end,
            decision=decision,
            reasons=reasons,
            intervals=intervals,
            units_needed=needed,
        )


def evaluate(run: RunInput) -> tuple[Gate, Look]:
    """Run the whole file through the gate, exactly as if its results had arrived one at a time."""
    gate = Gate(
        run.config,
        run.questions,
        # An outage is known from the start here, so no earlier look may promote either.
        state="incomplete" if run.state == "incomplete" else "running",
        judge=run.judge,
        hard_checks=run.hard_checks,
    )
    for label in run.human_scores:
        gate.units.add_human(label)
    for result in run.results:
        if result.run_id != run.run_id:
            raise ValueError(f"Result {result.trace_id} belongs to run {result.run_id}, not {run.run_id}.")
        gate.add_result(result, run.latency_ms.get(result.trace_id))
    gate.advance()
    return gate, gate.finish(run.state)
