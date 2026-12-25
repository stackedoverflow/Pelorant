"""The dashboard measurements of contracts/metrics.json, read from traces.

Every number carries the traces behind it, so a screen can always open the answers. No data
is null, never 0: an idle hour and a free hour must not look the same.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, get_args

import numpy as np

from .answer_key import Verdict, VerdictKind
from .query import rerank_effect
from .records import StageName, Trace

TRACE_CAP = 50
MAX_BUCKETS = 5_000
NO_DATA = "no traces with this value"
NO_CHECK = "no answer in this selection was marked by code"
GATEWAY_NOT_RECORDED = "these traces don't record time spent waiting for other services"

Unit = Literal["ms", "nano_dollars", "tokens", "count", "share", "score"]
Better = Literal["lower", "higher"] | None


@dataclass(frozen=True, slots=True)
class Spec:
    unit: Unit
    statistics: tuple[str, ...]
    better: Better = None


_TIMES = ("p50", "p95", "p99")
_TOKENS = Spec("tokens", ("mean", "sum"))
# Mirrors the `measurements` list of contracts/metrics.json; a test compares the two.
MEASUREMENTS: dict[str, Spec] = {
    "time.total": Spec("ms", _TIMES, "lower"),
    "time.first_token": Spec("ms", _TIMES, "lower"),
    "time.stage": Spec("ms", _TIMES, "lower"),
    "time.gateway": Spec("ms", _TIMES, "lower"),
    "cost.answer": Spec("nano_dollars", ("mean", "p50", "p95", "sum"), "lower"),
    "tokens.input": _TOKENS,
    "tokens.cached": _TOKENS,
    "tokens.output": _TOKENS,
    "traffic.questions": Spec("count", ("sum",)),
    "outcome.answered": Spec("share", ("share",)),
    "outcome.refused": Spec("share", ("share",)),
    "outcome.incomplete": Spec("share", ("share",), "lower"),
    "outcome.error": Spec("share", ("share",), "lower"),
    "outcome.degraded": Spec("share", ("share",), "lower"),
    "rerank.changed_prompt": Spec("share", ("share",)),
    "cache.hit": Spec("share", ("share",)),
    "check.unclear": Spec("share", ("share",), "lower"),
    # The highest rerank score among the passages packed, in the record's millionths.
    "score.best": Spec("score", ("p50", "p95")),
}


@dataclass(frozen=True, slots=True)
class Observation:
    """A trace plus what is known about it from outside: its question's groups and verdict."""

    trace: Trace
    groups: tuple[str, ...] = ()
    verdict: Verdict | None = None


@dataclass(frozen=True, slots=True)
class Filter:
    """`end` is exclusive. Experiments, replays and shadow requests stay out unless asked for."""

    release_id: str | None = None
    role: str | None = None
    group: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    kinds: tuple[str, ...] = ("live", "eval")
    traffic: str | None = None

    def __post_init__(self) -> None:
        if any(t is not None and t.tzinfo is None for t in (self.start, self.end)):
            raise ValueError("filter times need a time zone")

    def matches(self, item: Observation) -> bool:
        trace = item.trace
        return (
            trace.kind in self.kinds
            and self.release_id in (None, trace.used.release_id)
            and self.role in (None, trace.role)
            and self.traffic in (None, trace.traffic)
            and (self.group is None or self.group in item.groups)
            and (self.start is None or trace.started_at >= self.start)
            and (self.end is None or trace.started_at < self.end)
        )


def select(items: Iterable[Observation], wanted: Filter) -> list[Observation]:
    chosen = [i for i in items if wanted.matches(i)]
    if len({i.trace.trace_id for i in chosen}) != len(chosen):
        raise ValueError("a trace appears twice")
    return chosen


@dataclass(frozen=True, slots=True)
class Measurement:
    name: str
    stage: str | None
    unit: Unit
    better: Better
    values: tuple[tuple[str, float | None], ...]
    samples: int
    # Traces in the selection that have no value for this, so a thin sample is visible.
    missing: int
    reason: str | None
    # For a share, the traces counted in it; otherwise all samples. Slowest or dearest first.
    trace_ids: tuple[str, ...]
    behind: int
    estimated: int = 0
    # Which kinds of traffic are mixed in, so replayed or simulated numbers can be labelled.
    traffic: tuple[str, ...] = ()

    def value(self, statistic: str) -> float | None:
        return dict(self.values)[statistic]


@dataclass(frozen=True, slots=True)
class _Sample:
    value: float | None
    item: Observation
    estimated: bool = False


def _stage_us(trace: Trace, stage: str) -> int | None:
    found = [s.duration_us for s in trace.stages if s.name == stage and s.status != "skipped"]
    return sum(found) if found else None


def _read(name: str, item: Observation, stage: str | None) -> float | None:
    """One trace's value, or None when the trace has no say in this measurement."""
    trace = item.trace
    match name:
        case "time.total":
            return trace.total_us / 1000
        case "time.gateway":
            waited = trace.upstream_wait_us
            return None if waited is None else (trace.total_us - waited) / 1000
        case "time.first_token":
            return None if trace.first_token_us is None else trace.first_token_us / 1000
        case "time.stage":
            us = _stage_us(trace, stage or "")
            return None if us is None else us / 1000
        case "cost.answer":
            return trace.cost_nano
        case "tokens.input":
            return sum(c.input_tokens for c in trace.calls)
        case "tokens.cached":
            return sum(c.cached_tokens for c in trace.calls)
        case "tokens.output":
            return sum(c.output_tokens for c in trace.calls)
        case "traffic.questions":
            return 1
        case "outcome.degraded":
            return float(bool(trace.degraded))
        case "cache.hit":
            return float(trace.cached_from is not None)
        case "rerank.changed_prompt":
            effect = rerank_effect(trace)
            # A replay that can't rebuild the real prompt can't say what reranking changed.
            if effect is None or not effect.replay_matches:
                return None
            return float(bool(effect.moved_in or effect.moved_out))
        case "score.best":
            scores = [
                p.rerank_score
                for p in trace.passages
                if p.prompt_position is not None and p.rerank_score is not None
            ]
            return max(scores, default=None)
        case "check.unclear":
            return None if item.verdict is None else float(item.verdict.verdict is VerdictKind.UNCLEAR)
        case _:
            return float(trace.outcome == name.removeprefix("outcome."))


def _statistic(statistic: str, values: Sequence[float]) -> float:
    if statistic == "sum":
        return sum(values)
    if statistic in ("mean", "share"):
        return math.fsum(values) / len(values)
    return float(np.percentile(values, int(statistic.removeprefix("p"))))


def _row(name: str, stage: str | None, chosen: Sequence[Observation]) -> Measurement:
    spec = MEASUREMENTS[name]
    estimates = spec.unit in ("tokens", "nano_dollars")
    samples = [
        _Sample(
            _read(name, item, stage),
            item,
            estimates and any(c.usage_source == "estimate" for c in item.trace.calls),
        )
        for item in chosen
    ]
    have = [(s.value, s) for s in samples if s.value is not None]
    values = [v for v, _ in have]
    # A share opens the answers it counts, slowest first; a value opens its largest first.
    listed: list[tuple[float, str]] = sorted(
        (-(s.item.trace.total_us if spec.unit in ("share", "count") else v), s.item.trace.trace_id)
        for v, s in have
        if spec.unit != "share" or v
    )
    reason = None
    if not values:
        reason = {"time.gateway": GATEWAY_NOT_RECORDED, "check.unclear": NO_CHECK}.get(name, NO_DATA)
    return Measurement(
        name,
        stage,
        spec.unit,
        spec.better,
        tuple((s, _statistic(s, values) if values else None) for s in spec.statistics),
        len(values),
        len(chosen) - len(values),
        reason,
        tuple(trace_id for _, trace_id in listed[:TRACE_CAP]),
        len(listed),
        sum(s.estimated for _, s in have),
        tuple(sorted({s.item.trace.traffic for _, s in have})),
    )


def _stages_in(chosen: Iterable[Observation]) -> list[str]:
    present = {s.name for i in chosen for s in i.trace.stages if s.status != "skipped"}
    return [name for name in get_args(StageName) if name in present]


def measure(items: Iterable[Observation], name: str, wanted: Filter | None = None) -> list[Measurement]:
    """One row, or one per stage for `time.stage`, in pipeline order."""
    chosen = select(items, wanted or Filter())
    if name == "time.stage":
        return [_row(name, stage, chosen) for stage in _stages_in(chosen)]
    return [_row(name, None, chosen)]


@dataclass(frozen=True, slots=True)
class Point:
    start: datetime
    rows: tuple[Measurement, ...]


def _floor(moment: datetime, size: Literal["hour", "day"]) -> datetime:
    utc = moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    return utc.replace(hour=0) if size == "day" else utc


def series(
    items: Iterable[Observation], name: str, size: Literal["hour", "day"], wanted: Filter | None = None
) -> list[Point]:
    """Every UTC bucket in the range, empty ones included. The range defaults to the data's."""
    wanted = wanted or Filter()
    chosen = select(items, wanted)
    moments = [i.trace.started_at for i in chosen]
    first = wanted.start or min(moments, default=None)
    last = wanted.end - timedelta(microseconds=1) if wanted.end else max(moments, default=None)
    if first is None or last is None:
        return []
    step = timedelta(hours=1) if size == "hour" else timedelta(days=1)
    start = _floor(first, size)
    count = (_floor(last, size) - start) // step + 1
    if count > MAX_BUCKETS:
        raise ValueError(f"{count} buckets; narrow the range or use days (limit {MAX_BUCKETS})")
    buckets: dict[datetime, list[Observation]] = {start + step * i: [] for i in range(count)}
    for item in chosen:
        buckets[_floor(item.trace.started_at, size)].append(item)
    stages: list[str | None] = [*_stages_in(chosen)] if name == "time.stage" else [None]
    return [Point(at, tuple(_row(name, s, inside) for s in stages)) for at, inside in buckets.items()]


def _decades(first: int, last: int) -> tuple[int, ...]:
    return (*(int(m * 10**e) for e in range(first, last) for m in (1, 2, 5)), int(10**last))


# Fixed 1-2-5 edges, so histograms of different selections line up bar for bar.
TIME_EDGES_MS = _decades(0, 5)
COST_EDGES_NANO = _decades(3, 9)


@dataclass(frozen=True, slots=True)
class Bar:
    """Values from `lower` up to but not including `upper`; no `upper` on the last bar."""

    lower: int
    upper: int | None
    count: int
    trace_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Histogram:
    name: str
    stage: str | None
    unit: Unit
    samples: int
    # Empty when there is nothing to draw.
    bars: tuple[Bar, ...]
    reason: str | None


def histogram(
    items: Iterable[Observation], name: str, wanted: Filter | None = None, stage: str | None = None
) -> Histogram:
    spec = MEASUREMENTS[name]
    if spec.unit not in ("ms", "nano_dollars") or (name == "time.stage") != (stage is not None):
        raise ValueError(f"{name}: histograms are for time and cost, with a stage only for time.stage")
    chosen = select(items, wanted or Filter())
    row = _row(name, stage, chosen)
    if not row.samples:
        return Histogram(name, stage, spec.unit, 0, (), row.reason)
    edges = (0, *(TIME_EDGES_MS if spec.unit == "ms" else COST_EDGES_NANO))
    values = [(v, i.trace.trace_id) for i in chosen if (v := _read(name, i, stage)) is not None]
    bars = []
    for lower, upper in zip(edges, (*edges[1:], None), strict=True):
        inside = sorted((-v, t) for v, t in values if v >= lower and (upper is None or v < upper))
        bars.append(Bar(lower, upper, len(inside), tuple(t for _, t in inside[:TRACE_CAP])))
    return Histogram(name, stage, spec.unit, len(values), tuple(bars), None)
