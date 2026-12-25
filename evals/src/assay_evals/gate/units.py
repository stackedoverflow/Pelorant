"""Turns results, in whatever order they arrive, into unit differences in the recorded order."""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from assay_evals.gate.config import GateConfig
from assay_evals.gate.inputs import HumanScore, Judge, Question, Result, Role
from assay_evals.gate.metrics import Metric
from assay_evals.gate.order import labelled_units, unit_order

ROLES: tuple[Role, Role] = ("live", "candidate")
Calibration = Literal["code", "judge_labelled", "judge_unlabelled", "judge_same_family"]


@dataclass(frozen=True, slots=True)
class Delta:
    """One unit's numbers for one set of its questions."""

    difference: float
    """What the gate is fed: candidate minus live, flipped, and scaled into [-1, 1] for a judge."""
    live: float
    candidate: float
    questions: int


@dataclass(frozen=True, slots=True)
class Unit:
    position: int
    unit_id: str
    questions: tuple[str, ...]
    primary: Delta | None
    latency: Delta | None
    groups: dict[str, Delta]
    unaccepted: int
    labelled: bool


@dataclass(slots=True)
class Counts:
    units_planned: int = 0
    units_entered: int = 0
    units_skipped: int = 0
    """Units with no question that has a result from both releases."""
    units_waiting: int = 0
    """Units not yet taken: still running, waiting for a label, or left over after the decision."""
    units_labelled: int = 0
    questions_planned: int = 0
    questions_used: int = 0
    questions_unpaired: int = 0
    questions_unaccepted: int = 0
    failed: dict[str, dict[str, int]] = field(default_factory=lambda: {role: {} for role in ROLES})


@dataclass(frozen=True, slots=True)
class _Scored:
    value: float | None
    latency: float
    failed: str | None


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


class Units:
    """Holds early results until their unit's turn (contracts/gate.md, "Order")."""

    def __init__(
        self, config: GateConfig, metric: Metric, questions: Sequence[Question], judge: Judge | None
    ) -> None:
        self.config = config
        self.metric = metric
        self.questions: dict[str, Question] = {}
        by_unit: dict[str, list[Question]] = {}
        for question in questions:
            if question.question_id in self.questions:
                raise ValueError(f"Question {question.question_id} is listed twice.")
            self.questions[question.question_id] = question
            by_unit.setdefault(question.unit_id, []).append(question)
        self.by_unit = {unit: sorted(qs, key=lambda q: q.question_id) for unit, qs in by_unit.items()}
        self.order = unit_order(config.seed, self.by_unit)
        self.groups = sorted({g for q in questions for g in q.groups})
        self.cursor = 0
        self.counts = Counts(
            units_planned=len(self.order),
            units_waiting=len(self.order),
            questions_planned=len(self.questions),
        )
        self._results: dict[tuple[str, Role], _Scored] = {}
        self._human: dict[tuple[str, Role], float] = {}

        judged = metric.scored_by == "judge"
        self.share = config.label_share_bp / 10_000 if judged else 0.0
        self.chosen = (
            labelled_units(config.seed, self.by_unit, config.label_share_bp) if judged else frozenset()
        )
        # Z lies within 2 / p - 1, so dividing by it keeps the gate's input in [-1, 1].
        self.scale = 2.0 / self.share - 1.0 if self.share else 1.0
        self.calibration: Calibration = "code"
        if judged:
            if judge is None or not self.share:
                self.calibration = "judge_unlabelled"
            elif judge.judge_family.casefold() == judge.answer_family.casefold():
                self.calibration = "judge_same_family"
            else:
                self.calibration = "judge_labelled"

    def add_result(self, result: Result, latency_ms: int | None) -> None:
        question = self.questions.get(result.question_id)
        where = f"The {result.release_role} result for question {result.question_id}"
        if question is None:
            raise ValueError(f"{where} is for a question that is not in the plan.")
        if result.unit_id != question.unit_id or set(result.groups) != set(question.groups):
            raise ValueError(f"{where} disagrees with the plan about its unit or groups.")
        key = (result.question_id, result.release_role)
        if key in self._results:
            raise ValueError(f"{where} appears twice.")
        if result.failed is not None:
            value: float | None = self.metric.worst
            latency = 0.0
        else:
            value = result.scores.get(self.metric.name)
            if value is not None and not 0.0 <= value <= 1.0:
                raise ValueError(f"{where} has a {self.metric.name} score outside 0 to 1.")
            if latency_ms is None:
                raise ValueError(f"{where} has no latency, so the latency alarm can't be checked.")
            latency = 1.0 if latency_ms <= self.config.latency_budget_ms else 0.0
        self._results[key] = _Scored(value, latency, result.failed)

    def add_human(self, label: HumanScore) -> None:
        key = (label.question_id, label.release_role)
        if label.question_id not in self.questions:
            raise ValueError(f"A human score names question {label.question_id}, which is not in the plan.")
        if key in self._human:
            raise ValueError(f"Question {label.question_id} has two human scores for {label.release_role}.")
        self._human[key] = label.score

    def _paired(self, unit_id: str) -> list[tuple[Question, _Scored, _Scored]]:
        found = []
        for question in self.by_unit[unit_id]:
            live = self._results.get((question.question_id, "live"))
            candidate = self._results.get((question.question_id, "candidate"))
            if live is not None and candidate is not None:
                found.append((question, live, candidate))
        return found

    def _missing_label(self, unit_id: str) -> bool:
        if unit_id not in self.chosen:
            return False
        return any(
            (q.question_id, role) not in self._human
            for q, live, candidate in self._paired(unit_id)
            if live.value is not None and candidate.value is not None
            for role, scored in zip(ROLES, (live, candidate), strict=True)
            if scored.failed is None
        )

    def take(self, finished: bool) -> Unit | None:
        """The next unit in order, or None while it must wait. `finished`: no more results will come."""
        flip = 1.0 if self.metric.better == "higher" else -1.0
        while self.cursor < len(self.order):
            unit_id = self.order[self.cursor]
            paired = self._paired(unit_id)
            complete = len(paired) == len(self.by_unit[unit_id])
            if (not complete and not finished) or self._missing_label(unit_id):
                return None
            self.cursor += 1
            self.counts.units_waiting -= 1
            self.counts.questions_unpaired += len(self.by_unit[unit_id]) - len(paired)
            if not paired:
                self.counts.units_skipped += 1
                continue
            return self._build(unit_id, paired, flip)
        return None

    def _primary(
        self, rows: Sequence[tuple[Question, _Scored, _Scored]], labelled: bool, flip: float
    ) -> Delta | None:
        usable = [
            (q, live, candidate, live.value, candidate.value)
            for q, live, candidate in rows
            if live.value is not None and candidate.value is not None
        ]
        if not usable:
            return None
        live_mean = _mean([row[3] for row in usable])
        candidate_mean = _mean([row[4] for row in usable])
        difference = flip * (candidate_mean - live_mean)
        if labelled and self.share:
            # A failed answer has a known score, so it needs no person to judge it.
            human = {
                role: _mean(
                    [
                        self.metric.worst if scored.failed else self._human[(q.question_id, role)]
                        for q, live, candidate, _, _ in usable
                        for scored in [live if role == "live" else candidate]
                    ]
                )
                for role in ROLES
            }
            difference += (flip * (human["candidate"] - human["live"]) - difference) / self.share
        difference = max(-1.0, min(1.0, difference / self.scale))
        return Delta(difference, live_mean, candidate_mean, len(usable))

    def _build(self, unit_id: str, paired: list[tuple[Question, _Scored, _Scored]], flip: float) -> Unit:
        labelled = unit_id in self.chosen
        primary = self._primary(paired, labelled, flip)
        live_in = _mean([live.latency for _, live, _ in paired])
        candidate_in = _mean([candidate.latency for _, _, candidate in paired])
        latency = Delta(candidate_in - live_in, live_in, candidate_in, len(paired))
        groups = {}
        for group in sorted({g for q, _, _ in paired for g in q.groups}):
            delta = self._primary([row for row in paired if group in row[0].groups], labelled, flip)
            if delta is not None:
                groups[group] = delta
        unaccepted = sum(not q.accepted for q, _, _ in paired)
        counts = self.counts
        counts.units_entered += 1
        counts.units_labelled += labelled
        counts.questions_used += len(paired)
        counts.questions_unaccepted += unaccepted
        for _, live, candidate in paired:
            for role, scored in zip(ROLES, (live, candidate), strict=True):
                if scored.failed is not None:
                    counts.failed[role][scored.failed] = counts.failed[role].get(scored.failed, 0) + 1
        return Unit(
            position=counts.units_entered,
            unit_id=unit_id,
            questions=tuple(q.question_id for q, _, _ in paired),
            primary=primary,
            latency=latency,
            groups=groups,
            unaccepted=unaccepted,
            labelled=labelled,
        )
