"""Dashboard numbers. Every statistic comes from pelorant_evals.metrics; this only fetches and shapes."""

import asyncio
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pelorant_evals.metrics import Filter, Histogram, Measurement, Observation, histogram, measure, series
from pelorant_evals.metrics.measurements import MAX_BUCKETS, MEASUREMENTS, Point
from pelorant_evals.metrics.records import Trace
from pydantic import ValidationError
from sqlalchemy import text

from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import Invalid

from . import shapes
from .common import KINDS, release_numbers

log = logging.getLogger("pelorant.platform")

# The newest answers one request reads. `read` and `matched` in the reply say when it was reached.
READ_LIMIT = 20_000
DEFAULT_RANGE = timedelta(days=30)
_HISTOGRAMS = ("time.total", "time.first_token", "time.gateway", "cost.answer")
# What each measurement reads beyond the scalar fields. Everything else stays in the database.
_HEAVY = ("stages", "passages", "calls")
_NEEDS: dict[str, tuple[str, ...]] = {
    "time.stage": ("stages",),
    "cost.answer": ("calls",),
    "tokens.input": ("calls",),
    "tokens.cached": ("calls",),
    "tokens.output": ("calls",),
    "rerank.changed_prompt": ("stages", "passages"),
    "score.best": ("passages",),
}
_NEVER = ["why", "decisions", "prompt", "claims", "answer", "access", "experiment", "amended"]


@dataclass(frozen=True)
class Selection:
    start: datetime
    end: datetime
    release: str | None = None
    role: str | None = None
    kinds: tuple[str, ...] = ("live", "eval")

    def filter(self) -> Filter:
        return Filter(
            release_id=self.release, role=self.role, start=self.start, end=self.end, kinds=self.kinds
        )

    def where(self, ctx: RequestContext, domain_id: UUID) -> tuple[str, dict[str, object]]:
        clauses = [
            "org_id = :o", "domain_id = :d", "kind = ANY(:kinds)", "started_at >= :start", "started_at < :end"
        ]  # fmt: skip
        values: dict[str, object] = {
            "o": ctx.org, "d": domain_id, "kinds": list(self.kinds), "start": self.start, "end": self.end
        }  # fmt: skip
        if self.release is not None:
            clauses.append("release_id = :release")
            values["release"] = self.release
        if self.role is not None:
            clauses.append("role = :role")
            values["role"] = self.role
        return " AND ".join(clauses), values


async def stored_records(
    ctx: RequestContext, domain_id: UUID, wanted: Selection, needs: Sequence[str], limit: int
) -> list[str]:
    """The newest matching records as JSON text, cut down to what `needs` names."""
    where, values = wanted.where(ctx, domain_id)
    # The IDs are chosen first: cutting a record down costs far more than finding it, so only the
    # ones that will be read are cut. Each kind is read in the order of traces_by_time.
    newest = "ORDER BY started_at DESC, trace_id LIMIT :n"
    each = " UNION ALL ".join(
        f"(SELECT trace_id, started_at FROM traces WHERE {where} AND kind = '{kind}' {newest})"  # noqa: S608
        for kind in KINDS
        if kind in wanted.kinds
    )
    dropped = _NEVER + [name for name in _HEAVY if name not in needs]
    empty = ", ".join(f'"{name}": []' for name in ["claims", *(n for n in _HEAVY if n not in needs)])
    sql = (
        f"WITH wanted AS MATERIALIZED (SELECT trace_id FROM ({each}) u {newest}) "  # noqa: S608
        "SELECT ((t.record - CAST(:dropped AS text[])) || CAST(:empty AS jsonb))::text "
        "FROM wanted w JOIN traces t ON t.org_id = :o AND t.trace_id = w.trace_id "
        "ORDER BY t.started_at DESC, t.trace_id"
    )
    filled = '{"answer": null, ' + empty + "}"
    rows = await ctx.conn.execute(text(sql), {**values, "dropped": dropped, "empty": filled, "n": limit})
    return list(rows.scalars())


def observations(records: Sequence[str]) -> list[Observation]:
    """A record the metrics can't read is left out and logged, so `read` falls short of `matched`."""
    out = []
    for record in records:
        try:
            out.append(Observation(Trace.model_validate_json(record)))
        except ValidationError as error:
            log.error("a stored trace doesn't fit the record the metrics read: %s", error.errors()[0]["loc"])
    return out


def _measured(row: Measurement) -> shapes.Measured:
    return shapes.Measured(
        stage=row.stage,
        values=dict(row.values),
        samples=row.samples,
        missing=row.missing,
        reason=row.reason,
        estimated=row.estimated,
        trace_ids=[UUID(t) for t in row.trace_ids],
        behind=row.behind,
    )


def _histogram(bars: Histogram) -> shapes.Histogram:
    return shapes.Histogram(
        bars=[
            shapes.Bar(lower=b.lower, upper=b.upper, count=b.count, trace_ids=[UUID(t) for t in b.trace_ids])
            for b in bars.bars
        ]
    )


def _compute(
    records: Sequence[str], metric: str, by: Literal["hour", "day"], wanted: Filter
) -> tuple[list[Measurement], list[Point], Histogram | None, int]:
    items = observations(records)
    bars = histogram(items, metric, wanted) if metric in _HISTOGRAMS else None
    return measure(items, metric, wanted), series(items, metric, by, wanted), bars, len(items)


async def _live_releases(
    ctx: RequestContext, domain_id: UUID, start: datetime, end: datetime
) -> list[shapes.LiveRelease]:
    numbers = await release_numbers(ctx, domain_id)
    rows = await ctx.conn.execute(
        text(
            "SELECT at, after->>'live_release' AS release_id FROM traffic_history "
            "WHERE org_id = :o AND domain_id = :d AND at >= :start AND at < :end "
            "AND after->>'live_release' IS DISTINCT FROM before->>'live_release' ORDER BY at"
        ),
        {"o": ctx.org, "d": domain_id, "start": start, "end": end},
    )
    return [
        shapes.LiveRelease(release_id=r.release_id, number=numbers[r.release_id], live_from=r.at)
        for r in rows
        if r.release_id in numbers
    ]


async def analytics(
    ctx: RequestContext,
    domain_id: UUID,
    *,
    metric: str,
    by: Literal["hour", "day"],
    start: datetime | None,
    end: datetime | None,
    release: str | None,
    role: str | None,
    kind: str | None,
) -> shapes.Analytics:
    spec = MEASUREMENTS.get(metric)
    if spec is None:
        raise Invalid(f"There is no metric by that name. Choose one of: {', '.join(MEASUREMENTS)}.")
    end = end or datetime.now(UTC)
    start = start or end - DEFAULT_RANGE
    if start.tzinfo is None or end.tzinfo is None or start >= end:
        raise Invalid("Give `from` and `to` with a time zone, `from` first.")
    step = timedelta(hours=1) if by == "hour" else timedelta(days=1)
    if (end - start) / step >= MAX_BUCKETS:
        raise Invalid("That range has too many points. Narrow it or choose days.")
    wanted = Selection(start, end, release, role, ("live", "eval") if kind is None else (kind,))
    where, values = wanted.where(ctx, domain_id)
    matched = (
        await ctx.conn.execute(text(f"SELECT count(*) FROM traces WHERE {where}"), values)  # noqa: S608
    ).scalar() or 0
    records = await stored_records(ctx, domain_id, wanted, _NEEDS.get(metric, ()), READ_LIMIT)
    if matched > len(records) and records:
        # Older answers weren't read, so the range shown starts where the reading did.
        oldest = datetime.fromisoformat(json.loads(records[-1])["started_at"])
        wanted = Selection(oldest, end, release, role, wanted.kinds)
    total, points, bars, read = await asyncio.to_thread(_compute, records, metric, by, wanted.filter())
    return shapes.Analytics(
        metric=metric,
        unit=spec.unit,
        better=spec.better,
        from_=wanted.start,
        to=end,
        total=[_measured(r) for r in total],
        points=[shapes.Point(start=p.start, rows=[_measured(r) for r in p.rows]) for p in points],
        releases=await _live_releases(ctx, domain_id, wanted.start, end),
        histogram=None if bars is None else _histogram(bars),
        read=read,
        matched=matched,
    )
