"""Which units are in, in the recorded order, and what each one contributes (gate.md)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pelorant_evals.gate.inputs import GateInput, Question, Side
from pelorant_evals.gate.metrics import Metric
from pelorant_evals.gate.order import label_bucket, unit_order


@dataclass(frozen=True, slots=True)
class Delta:
    """One unit's candidate minus live, in the metric's own units, above 0 favouring the candidate."""

    value: float
    questions: int


@dataclass(frozen=True, slots=True)
class Unit:
    unit_id: str
    primary: Delta | None
    latency: Delta | None
    groups: dict[str, Delta]
    """Critical groups only."""
    unaccepted: int


@dataclass(frozen=True, slots=True)
class Entered:
    units: list[Unit]
    used_up: bool
    """The run has ended and every unit listed has had its turn."""
    share: float
    """The labelled share p for a judge-scored metric, or 0 when no correction applies."""

    @property
    def scale(self) -> float:
        """B: the corrected differences lie within 2 / p - 1."""
        return 2.0 / self.share - 1.0 if self.share else 1.0


Pair = tuple[Question, Side, Side]


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def _score(side: Side, metric: Metric) -> float | None:
    """A failure gets the worst value, so it never helps and is never dropped."""
    if side.failed is not None:
        return metric.worst
    if side.score is not None and not 0.0 <= side.score <= 1.0:
        raise ValueError(f"A {metric.name} score is outside 0 to 1: {side.score}.")
    return side.score


def _applicable(pairs: Sequence[Pair], metric: Metric) -> list[tuple[Side, Side, float, float]]:
    found = []
    for _, live, candidate in pairs:
        before, after = _score(live, metric), _score(candidate, metric)
        if before is not None and after is not None:
            found.append((live, candidate, before, after))
    return found


def _primary(pairs: Sequence[Pair], metric: Metric, share: float, labelled: bool) -> Delta | None:
    rows = _applicable(pairs, metric)
    if not rows:
        return None
    flip = 1.0 if metric.better == "higher" else -1.0
    value = flip * (_mean([r[3] for r in rows]) - _mean([r[2] for r in rows]))
    if labelled:
        # `_missing_label` has already held back units with an answer nobody scored.
        live = [metric.worst if r[0].failed is not None else r[0].human for r in rows]
        candidate = [metric.worst if r[1].failed is not None else r[1].human for r in rows]
        human = flip * (
            _mean([h for h in candidate if h is not None]) - _mean([h for h in live if h is not None])
        )
        value += (human - value) / share
    return Delta(value, len(rows))


def _missing_label(pairs: Sequence[Pair], metric: Metric) -> bool:
    return any(
        side.failed is None and side.human is None
        for live, candidate, _, _ in _applicable(pairs, metric)
        for side in (live, candidate)
    )


def _latency(pairs: Sequence[Pair], budget_ms: int) -> Delta | None:
    def within(side: Side) -> float | None:
        if side.failed is not None:
            return 0.0
        return None if side.latency_ms is None else float(side.latency_ms <= budget_ms)

    rows = []
    for _, live, candidate in pairs:
        before, after = within(live), within(candidate)
        if before is not None and after is not None:
            rows.append((before, after))
    if not rows:
        return None
    return Delta(_mean([r[1] for r in rows]) - _mean([r[0] for r in rows]), len(rows))


def enter(gate_input: GateInput, metric: Metric) -> Entered:
    """Take units in order until one has to wait. Results that arrived early stay behind it."""
    config, complete = gate_input.config, gate_input.run.state == "complete"
    by_unit: dict[str, list[Question]] = {}
    for question in gate_input.questions:
        by_unit.setdefault(question.unit, []).append(question)
    share = config.label_share_bp / 10_000 if metric.scored_by == "judge" else 0.0
    critical = [g.group for g in config.critical_groups]

    entered: list[Unit] = []
    # Live sessions aren't known in advance, and shuffling a growing list would change the past.
    canary = gate_input.run.stage == "canary"
    for unit_id in list(by_unit) if canary else unit_order(config.seed, by_unit):
        if len(entered) >= config.max_units:
            return Entered(entered, False, share)
        questions = sorted(by_unit[unit_id], key=lambda q: q.question_id)
        pairs = [
            (q, q.live, q.candidate) for q in questions if q.live is not None and q.candidate is not None
        ]
        if len(pairs) < len(questions) and not complete:
            return Entered(entered, False, share)
        labelled = bool(share) and label_bucket(config.seed, unit_id) < config.label_share_bp
        if labelled and _missing_label(pairs, metric):
            return Entered(entered, False, share)
        if not pairs:
            continue
        groups = {}
        for group in critical:
            members = [p for p in pairs if group in p[0].groups]
            delta = _primary(members, metric, share, labelled)
            if delta is not None:
                groups[group] = delta
        entered.append(
            Unit(
                unit_id=unit_id,
                primary=_primary(pairs, metric, share, labelled),
                latency=_latency(pairs, config.latency_budget_ms),
                groups=groups,
                unaccepted=sum(not q.accepted for q, _, _ in pairs),
            )
        )
    # More questions may still come while a run is going.
    return Entered(entered, gate_input.run.state != "running", share)
