"""Two releases side by side on the same questions: what moved, and where it was lost.

This explains a run. It decides nothing; promotion belongs to the gate.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from .aggregate import Aggregate, Score, aggregate, paired
from .answer_key import VerdictKind
from .outcomes import failure
from .query import Journey
from .records import Gold, Trace
from .score import Scorecard


@dataclass(frozen=True, slots=True)
class Answered:
    """One release's result for one question."""

    unit_id: str | None
    groups: tuple[str, ...]
    trace: Trace
    gold: Gold
    card: Scorecard

    @property
    def right(self) -> bool:
        return self.card.verdict.verdict is VerdictKind.RIGHT


# Pipeline order: the earliest loss is the one to fix first.
_LOSSES = ("retrieval", "access", "reranking", "packing")


def lost_stage(side: Answered) -> str | None:
    """The first stage that cost a wrong answer, from the record alone. None when right.

    "retrieval" also covers parsing and chunking faults: only a replay can tell them apart.
    """
    if side.right:
        return None
    if failure(side.trace, None):
        return "failed"
    if side.trace.cached_from is not None:
        return "cache"
    lost = {j.lost_at for j in side.card.journeys}
    if stage := next((s for s in _LOSSES if s in lost), None):
        return stage
    # An unanswerable question answered, or a refusal with the evidence in the prompt.
    if not side.gold.units() or side.trace.outcome == "refused":
        return "refusal"
    return "generation"


@dataclass(frozen=True, slots=True)
class Question:
    question_id: str
    live_trace_id: str
    candidate_trace_id: str
    lost_before: str | None
    lost_now: str | None
    evidence: tuple[tuple[Journey, Journey], ...]


@dataclass(frozen=True, slots=True)
class Movement:
    """Unclear answers count as not right, as they score 0."""

    group: str
    fixed: tuple[str, ...]
    broken: tuple[str, ...]
    still_failing: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MetricRow:
    metric: str
    group: str
    # All three cover the same questions: those with a value from both releases.
    live: Aggregate
    candidate: Aggregate
    # Flipped for lower-is-better metrics, so above 0 is always an improvement.
    change: Aggregate


@dataclass(frozen=True, slots=True)
class Comparison:
    rows: tuple[MetricRow, ...]
    movements: tuple[Movement, ...]
    # Every fixed, broken and still-failing question, so any count can be opened.
    questions: tuple[Question, ...]
    # Answered by only one release, so left out of everything above.
    unpaired: tuple[str, ...]


def compare(live: Sequence[Answered], candidate: Sequence[Answered], seed: int) -> Comparison:
    before = {a.card.question_id: a for a in live}
    after = {a.card.question_id: a for a in candidate}
    if len(before) != len(live) or len(after) != len(candidate):
        raise ValueError("a question appears twice in one release")
    both = sorted(before.keys() & after.keys())
    for q in both:
        a, b = before[q], after[q]
        if (a.unit_id, a.groups, a.gold) != (b.unit_id, b.groups, b.gold):
            raise ValueError(f"{q}: the releases disagree about the question itself")
    groups = ["all", *sorted({g for q in both for g in before[q].groups})]
    members = {g: [q for q in both if g == "all" or g in before[q].groups] for g in groups}

    def scores(side: dict[str, Answered], ids: list[str], metric: str) -> list[Score]:
        return [Score(q, side[q].unit_id, side[q].card.result(metric), side[q].groups) for q in ids]

    metrics = [r.metric for r in before[both[0]].card.results] if both else []
    rows = []
    for metric in metrics:
        for group, ids in members.items():
            measured = [
                q
                for q in ids
                if before[q].card.result(metric).value is not None
                and after[q].card.result(metric).value is not None
            ]
            rows.append(
                MetricRow(
                    metric,
                    group,
                    aggregate(scores(before, measured, metric), metric, group, seed),
                    aggregate(scores(after, measured, metric), metric, group, seed),
                    paired(scores(before, ids, metric), scores(after, ids, metric), metric, group, seed),
                )
            )
    movements = tuple(
        Movement(
            group,
            tuple(q for q in ids if not before[q].right and after[q].right),
            tuple(q for q in ids if before[q].right and not after[q].right),
            tuple(q for q in ids if not before[q].right and not after[q].right),
        )
        for group, ids in members.items()
    )
    questions = tuple(
        Question(
            q,
            before[q].trace.trace_id,
            after[q].trace.trace_id,
            lost_stage(before[q]),
            lost_stage(after[q]),
            tuple(zip(before[q].card.journeys, after[q].card.journeys, strict=True)),
        )
        for q in both
        if not (before[q].right and after[q].right)
    )
    return Comparison(tuple(rows), movements, questions, tuple(sorted(before.keys() ^ after.keys())))
