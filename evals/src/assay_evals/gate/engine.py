"""`decide`: the gate as a pure function of `gate_input`. The same input gives the same record."""

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from assay_evals.gate.config import config_sha256
from assay_evals.gate.estimate import units_needed
from assay_evals.gate.inputs import GateInput
from assay_evals.gate.interval import ALARM_FACTOR, Bounds, Sample
from assay_evals.gate.metrics import metric
from assay_evals.gate.rules import Decision, Interval, LookState, Reason, Series, reasons_for, table
from assay_evals.gate.units import Delta, Entered, enter

FINAL: tuple[Decision, ...] = ("promote", "roll_back", "inconclusive")
_Key = tuple[Series, str | None]


@dataclass(frozen=True, slots=True)
class Look:
    units: int
    decision: Decision
    reasons: list[Reason]
    intervals: list[Interval]


def _clip(value: float) -> float:
    return max(-1.0, min(1.0, value))


def _deltas(entered: Entered, units: int, key: _Key) -> list[Delta]:
    series, group = key
    found = []
    for unit in entered.units[:units]:
        if series == "group":
            delta = unit.groups.get(group or "")
        else:
            delta = unit.primary if series == "primary" else unit.latency
        if delta is not None:
            found.append(delta)
    return found


class _Evaluation:
    def __init__(self, gate_input: GateInput) -> None:
        self.input = gate_input
        self.config = gate_input.config
        self.metric = metric(self.config.primary_metric)
        self.entered = enter(gate_input, self.metric)
        judged = self.metric.scored_by == "judge"
        # An unstated judge family counts as the answer model's own.
        other_family = gate_input.run.judge_same_family is False
        self.may_gate = not judged or (self.config.label_share_bp > 0 and other_family)
        self.margins = {g.group: g.margin_bp for g in self.config.critical_groups}
        self.alarm_at = ALARM_FACTOR * (2 + len(self.margins))

    def line(self, key: _Key) -> float:
        series, group = key
        if series == "latency":
            margin = self.config.latency_margin_bp
        elif series == "group":
            margin = self.margins[group or ""]
        else:
            margin = 0 if self.config.mode == "improve" else self.config.margin_bp
        return -margin / 10_000 if margin else 0.0

    def scale(self, key: _Key) -> float:
        return 1.0 if key[0] == "latency" else self.entered.scale

    def fed(self, deltas: list[Delta], key: _Key) -> list[float]:
        scale = self.scale(key)
        return [_clip(d.value / scale) for d in deltas]

    def look(self, units: int, bounds: dict[_Key, Bounds]) -> Look:
        """Evaluate the first `units` units, carrying the running best in `bounds`."""
        keys: list[_Key] = [("primary", None), *(("group", g) for g in self.margins), ("latency", None)]
        intervals = []
        for key in keys:
            deltas = _deltas(self.entered, units, key)
            best = bounds.get(key, Bounds()).after(Sample.of(self.fed(deltas, key)), self.alarm_at)
            bounds[key] = best
            scale = self.scale(key)
            mean = _clip(math.fsum(d.value for d in deltas) / len(deltas)) if deltas else None
            intervals.append(
                Interval(
                    series=key[0],
                    group=key[1],
                    units=len(deltas),
                    questions=sum(d.questions for d in deltas),
                    mean=mean,
                    lower=_clip(best.lower * scale),
                    upper=_clip(best.upper * scale),
                    alarm_upper=_clip(best.alarm_upper * scale),
                    line=self.line(key),
                    crossed=best.inconsistent,
                )
            )
        reached = units >= self.config.max_units or (
            self.entered.used_up and units == len(self.entered.units)
        )
        state = LookState(
            intervals=intervals,
            hard_checks=self.input.hard_checks,
            scored_by=self.metric.scored_by,
            may_gate=self.may_gate,
            unaccepted=sum(u.unaccepted for u in self.entered.units[:units]),
            run_state=self.input.run.state,
            units=units,
            limit_reached=reached,
        )
        reasons = reasons_for(self.config, state)
        return Look(units, table(reasons, reached), reasons, intervals)

    def looks(self) -> list[Look]:
        """Every `look_every` units and at the end, stopping at the first final decision."""
        total, step = len(self.entered.units), self.config.look_every
        schedule = list(range(step, total + 1, step))
        ended = self.input.run.state == "complete" or self.entered.used_up or total >= self.config.max_units
        if ended and (not schedule or schedule[-1] != total):
            schedule.append(total)
        looks: list[Look] = []
        bounds: dict[_Key, Bounds] = {}
        for units in schedule:
            looks.append(self.look(units, bounds))
            if looks[-1].decision in FINAL:
                break
        return looks


def _reason(reason: Reason) -> dict[str, Any]:
    out = asdict(reason)
    if reason.group is None:
        del out["group"]
    return out


def _interval(interval: Interval) -> dict[str, Any]:
    out = asdict(interval)
    del out["questions"]
    if interval.group is None:
        del out["group"]
    return out


def decide(gate_input: Mapping[str, Any] | GateInput) -> dict[str, Any]:
    """Return the `gate_decision` record for a `gate_input` (contracts/records.schema.json)."""
    if not isinstance(gate_input, GateInput):
        gate_input = GateInput.model_validate(gate_input)
    evaluation = _Evaluation(gate_input)
    looks = evaluation.looks()
    if looks:
        last, number = looks[-1], len(looks)
    else:
        # No look is due yet. Only a failed hard check can act before the first one.
        last, number = evaluation.look(len(evaluation.entered.units), {}), 0
        if last.decision != "roll_back":
            last = Look(last.units, "hold", last.reasons, last.intervals)

    run = gate_input.run
    record: dict[str, Any] = {
        "decision_id": run.decision_id,
        "run_id": run.run_id,
        "config_sha256": config_sha256(gate_input.config),
        "stage": run.stage,
        "decision": last.decision,
        "look": number,
        "units": last.units,
        "decided_at": run.decided_at,
        "reasons": [_reason(r) for r in last.reasons],
        "looks": [
            {
                "look": index,
                "units": look.units,
                "decision": look.decision,
                "intervals": [_interval(i) for i in look.intervals],
            }
            for index, look in enumerate(looks, 1)
        ],
    }
    met = next(r.met for r in last.reasons if r.code == "primary_above_line")
    if last.decision in ("hold", "inconclusive") and not met:
        key: _Key = ("primary", None)
        values = evaluation.fed(_deltas(evaluation.entered, last.units, key), key)
        needed = units_needed(values, evaluation.line(key) / evaluation.scale(key), last.units)
        if needed is not None:
            record["units_needed"] = needed
    return record
