"""The decision record: everything needed to say why, and to redo the arithmetic."""

import hashlib
import math
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any

from assay_evals.gate.config import config_sha256
from assay_evals.gate.engine import Gate, Look
from assay_evals.gate.inputs import RunInput
from assay_evals.gate.interval import ALARM_FACTOR, REJECT_AT
from assay_evals.gate.rules import GROUP_QUESTIONS, Interval, Reason


def _reason(reason: Reason) -> dict[str, Any]:
    out: dict[str, Any] = {
        "code": reason.code,
        "met": reason.met,
        "value": reason.value,
        "line": reason.line,
    }
    if reason.group is not None:
        out["group"] = reason.group
    return out


def gate_decision(run: RunInput, look: Look, decided_at: datetime) -> dict[str, Any]:
    """The `gate_decision` record of contracts/records.schema.json."""
    digest = config_sha256(run.config)
    identity = f"{run.run_id}:{digest}:{run.stage}:{look.look}:{look.units}:{look.decision}"
    record: dict[str, Any] = {
        "decision_id": hashlib.sha256(identity.encode()).hexdigest()[:32],
        "run_id": run.run_id,
        "config_sha256": digest,
        "stage": run.stage,
        "decision": look.decision,
        "look": look.look,
        "units": look.units,
        "decided_at": decided_at.isoformat(),
        "reasons": [_reason(r) for r in look.reasons],
    }
    if look.units_needed is not None:
        record["units_needed"] = look.units_needed
    return record


def _state(row: Interval, questions: int) -> str:
    if questions < GROUP_QUESTIONS:
        return "too_few"
    if row.inconsistent:
        return "unclear"
    if row.lower > 0:
        return "better"
    if row.line is not None and row.lower > row.line:
        return "no_worse"
    return "worse" if row.upper < 0 else "unclear"


def _rows(gate: Gate, run: RunInput, look: Look) -> list[dict[str, Any]]:
    """`report_row` records: all questions first, then critical groups, then the other groups."""
    chosen = [i for i in look.intervals if i.scope != "latency"]
    chosen.sort(key=lambda i: (i.scope != "primary", not i.critical, i.group or ""))
    rows = []
    for i in chosen:
        deltas = gate.deltas(i.scope, i.group)
        live = math.fsum(d.live for d in deltas) / len(deltas) if deltas else None
        candidate = math.fsum(d.candidate for d in deltas) / len(deltas) if deltas else None
        improving = i.scope == "primary" and run.config.mode == "improve"
        margin = None if i.line is None or improving else round(-i.line * 10_000)
        rows.append(
            {
                "group": i.group or "all",
                "label": run.group_labels.get(i.group, i.group) if i.group else "All questions",
                "critical": i.critical,
                "questions": i.questions,
                "units": i.units,
                "live": live,
                "candidate": candidate,
                "change": i.mean,
                "lower": i.lower if deltas else None,
                "upper": i.upper if deltas else None,
                "alarm_upper": i.alarm_upper if deltas else None,
                "margin_bp": margin,
                "state": _state(i, i.questions),
            }
        )
    return rows


def _interval(interval: Interval) -> dict[str, Any]:
    return {**asdict(interval), "inconsistent": interval.inconsistent}


def build_record(gate: Gate, run: RunInput, look: Look, decided_at: datetime) -> dict[str, Any]:
    looks: Sequence[Look] = gate.looks if look.look else [look]
    counts = asdict(gate.units.counts)
    counts["units_waiting"] = len(gate.units.order) - gate.units.cursor
    share = gate.units.share
    return {
        "schema_version": 1,
        "decision": gate_decision(run, look, decided_at),
        "config": run.config.model_dump(mode="json"),
        "seed": run.config.seed,
        "run_state": run.state,
        "incomplete_reason": run.incomplete_reason,
        "metric": {
            "name": gate.metric.name,
            "better": gate.metric.better,
            "scored_by": gate.metric.scored_by,
        },
        "thresholds": {
            "reject_at": REJECT_AT,
            "alarms": 2 + len(gate.margins),
            "alarm_reject_at": ALARM_FACTOR * (2 + len(gate.margins)),
        },
        "judge": None if run.judge is None else run.judge.model_dump(mode="json"),
        "correction": {"label_share": share, "scale": gate.units.scale} if share else None,
        "hard_checks": [c.model_dump(mode="json", exclude_none=True) for c in run.hard_checks],
        "counts": counts,
        "rows": _rows(gate, run, look),
        "looks": [
            {
                "look": entry.look,
                "units": entry.units,
                "questions": entry.questions,
                "end": entry.end,
                "decision": entry.decision,
                "reasons": [_reason(r) for r in entry.reasons],
                "intervals": [_interval(i) for i in entry.intervals],
            }
            for entry in looks
        ],
        "units": [asdict(u) for u in gate.entered],
    }
