"""Single-release numbers (contracts/gate.md): mean over units, with a one-look 95% interval.

These describe one release. Comparing releases is the gate's job, not this module's.
"""

import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from .answer_key import Verdict, VerdictKind
from .records import Trace
from .result import METRICS, MetricResult, Reason

RESAMPLES = 10_000
MIN_QUESTIONS = 30
UNCLEAR_WARNING_SHARE = 0.05
_BATCH_CELLS = 1_000_000

Method = Literal["bootstrap", "wilson", "none"]


@dataclass(frozen=True, slots=True)
class Score:
    """One question's result and where it belongs."""

    question_id: str
    unit_id: str | None
    result: MetricResult
    groups: tuple[str, ...] = ()

    @property
    def unit(self) -> str:
        # A question with no cluster is its own unit.
        return self.unit_id or self.question_id


@dataclass(frozen=True, slots=True)
class Aggregate:
    metric: str
    group: str
    k: int | None
    questions: int
    units: int
    value: float | None
    lower: float | None
    upper: float | None
    method: Method
    too_few: bool
    seed: int
    resamples: int
    unit_means: tuple[tuple[str, float], ...]
    not_measured: tuple[tuple[str, Reason], ...]

    def stage_metric(self) -> dict[str, str | int | float | None]:
        """The `stage_metric` record of contracts/records.schema.json."""
        return {
            "stage": METRICS[self.metric].stage,
            "metric": self.metric,
            "k": self.k,
            "group": self.group,
            "units": self.units,
            "value": self.value,
            "lower": self.lower,
            "upper": self.upper,
            "method": self.method,
        }


def wilson(p: float, n: int) -> tuple[float, float]:
    """95% Wilson score interval."""
    z = statistics.NormalDist().inv_cdf(0.975)
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return max(0.0, (centre - half) / scale), min(1.0, (centre + half) / scale)


def bootstrap(means: Sequence[float], seed: int, resamples: int = RESAMPLES) -> tuple[float, float]:
    """Percentile bootstrap over units. The same means, order and seed give the same ends."""
    values = np.asarray(means, dtype=np.float64)
    rng = np.random.default_rng(seed)
    batch = max(1, _BATCH_CELLS // len(values))
    drawn = [
        values[rng.integers(0, len(values), size=(min(batch, resamples - done), len(values)))].mean(axis=1)
        for done in range(0, resamples, batch)
    ]
    lower, upper = np.percentile(np.concatenate(drawn), [2.5, 97.5])
    return float(lower), float(upper)


def aggregate(scores: Iterable[Score], metric: str, group: str, seed: int) -> Aggregate:
    """Average within each unit, then across units. Missing values are listed, not hidden."""
    rows = sorted((s for s in scores if s.result.metric == metric), key=lambda s: s.question_id)
    ids = [s.question_id for s in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{metric}: a question appears twice")
    if len({s.result.k for s in rows}) > 1:
        raise ValueError(f"{metric}: results were computed at different k")
    by_unit: dict[str, list[float]] = {}
    missing: list[tuple[str, Reason]] = []
    for row in rows:
        if row.result.value is None:
            missing.append((row.question_id, row.result.reason or Reason.NOTHING_TO_MEASURE))
        else:
            by_unit.setdefault(row.unit, []).append(row.result.value)
    spec = METRICS[metric]
    k = rows[0].result.k if rows else None
    return _summarise(
        metric, group, k, by_unit, missing, len(rows) - len(missing), (spec.low, spec.high), seed
    )


def paired(
    live: Iterable[Score], candidate: Iterable[Score], metric: str, group: str, seed: int
) -> Aggregate:
    """Candidate minus live on the same questions, flipped so that above 0 is always better.

    A one-look bootstrap for reading a run. Only the gate's confidence sequence may decide.
    """
    spec = METRICS[metric]
    sides = []
    for scores in (live, candidate):
        rows = [s for s in scores if s.result.metric == metric]
        by_id = {s.question_id: s for s in rows}
        if len(by_id) != len(rows):
            raise ValueError(f"{metric}: a question appears twice")
        sides.append(by_id)
    before, after = sides
    sign, span = (1 if spec.higher_is_better else -1), spec.high - spec.low
    by_unit: dict[str, list[float]] = {}
    missing: list[tuple[str, Reason]] = []
    for question in sorted(before.keys() | after.keys()):
        a, b = before.get(question), after.get(question)
        if a is None or b is None or a.result.value is None or b.result.value is None:
            # A question counts only when both releases have a result.
            absent = next((s.result.reason for s in (a, b) if s and s.result.reason), None)
            missing.append((question, absent or Reason.NOTHING_TO_MEASURE))
            continue
        if a.unit != b.unit or a.result.k != b.result.k:
            raise ValueError(f"{metric}: {question} was not measured the same way in both releases")
        by_unit.setdefault(a.unit, []).append(sign * (b.result.value - a.result.value))
    k = next((s.result.k for s in before.values()), None)
    count = sum(map(len, by_unit.values()))
    return _summarise(metric, group, k, by_unit, missing, count, (-span, span), seed)


def _summarise(
    metric: str,
    group: str,
    k: int | None,
    by_unit: Mapping[str, Sequence[float]],
    missing: Sequence[tuple[str, Reason]],
    questions: int,
    bounds: tuple[float, float],
    seed: int,
) -> Aggregate:
    units = tuple((unit, math.fsum(v) / len(v)) for unit, v in sorted(by_unit.items()))
    means = [mean for _, mean in units]
    value = math.fsum(means) / len(means) if means else None
    lower = upper = None
    method: Method = "none"
    if value is not None and questions >= MIN_QUESTIONS:
        if max(means) - min(means) < 1e-12:
            # Resampling identical values shows no uncertainty, which would be false.
            low, high = bounds
            a, b = wilson((value - low) / (high - low), len(means))
            lower, upper, method = low + a * (high - low), low + b * (high - low), "wilson"
        else:
            lower, upper = bootstrap(means, seed)
            method = "bootstrap"
    return Aggregate(
        metric, group, k, questions, len(units), value, lower, upper, method,
        questions < MIN_QUESTIONS, seed, RESAMPLES, units, tuple(missing),
    )  # fmt: skip


def by_group(scores: Sequence[Score], metric: str, seed: int) -> list[Aggregate]:
    """The overall row first, then each group by name."""
    groups = sorted({g for s in scores for g in s.groups})
    return [
        aggregate(scores, metric, "all", seed),
        *(aggregate([s for s in scores if g in s.groups], metric, g, seed) for g in groups),
    ]


def unclear_share(verdicts: Mapping[str, Verdict]) -> tuple[float | None, bool, tuple[str, ...]]:
    """Share of answers code couldn't settle, whether it passes the warning line, and which."""
    unclear = tuple(sorted(q for q, v in verdicts.items() if v.verdict is VerdictKind.UNCLEAR))
    if not verdicts:
        return None, False, unclear
    share = len(unclear) / len(verdicts)
    return share, share > UNCLEAR_WARNING_SHARE, unclear


@dataclass(frozen=True, slots=True)
class Latency:
    stage: str
    samples: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    slowest_trace: str


def latency(traces: Sequence[Trace]) -> list[Latency]:
    """p50, p95 and p99 per stage, first token and total, each pointing at its worst trace.

    Failed requests stay in: the time was spent.
    """
    samples: dict[str, list[tuple[int, str]]] = {}
    for trace in traces:
        for stage in trace.stages:
            if stage.status != "skipped":
                samples.setdefault(stage.name, []).append((stage.duration_us, trace.trace_id))
        if trace.first_token_us is not None:
            samples.setdefault("first_token", []).append((trace.first_token_us, trace.trace_id))
        samples.setdefault("total", []).append((trace.total_us, trace.trace_id))
    out = []
    for name, rows in sorted(samples.items()):
        p50, p95, p99 = (float(p) / 1000 for p in np.percentile([r[0] for r in rows], [50, 95, 99]))
        out.append(Latency(name, len(rows), p50, p95, p99, max(rows)[1]))
    return out
