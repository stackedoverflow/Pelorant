"""One answer in full: what is stored, and what this reader may see of the texts behind it."""

import asyncio
import hashlib
import json
import logging
from collections.abc import Mapping
from datetime import timedelta
from typing import Any
from uuid import UUID

from pelorant_evals.metrics import breakdown, check, measure, parse_key, parse_trace
from pydantic import ValidationError
from sqlalchemy import text

from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import NotFound
from pelorant_platform.core.permissions import Level, authorize

from . import analytics, shapes
from .common import QUESTION_IS_READABLE, Texts, release_numbers, release_ref
from .why import sentences

log = logging.getLogger("pelorant.platform")

# A comparison with fewer answers than this says too little to show.
USUAL_MIN = 30
USUAL_MAX = 2_000
USUAL_RANGE = timedelta(days=30)


async def stored(ctx: RequestContext, domain_id: UUID, trace_id: UUID) -> Mapping[Any, Any]:
    found = await ctx.conn.execute(
        text(
            "SELECT t.record, t.release_id, t.started_at, u.name AS asked_by FROM traces t "
            "LEFT JOIN users u ON u.org_id = t.org_id AND u.user_id = t.user_id "
            "WHERE t.org_id = :o AND t.domain_id = :d AND t.trace_id = :t"
        ),
        {"o": ctx.org, "d": domain_id, "t": trace_id},
    )
    row = found.mappings().first()
    if row is None:
        raise NotFound
    return row


async def _titles(ctx: RequestContext, records: list[dict[str, Any]]) -> dict[str, str]:
    """Titles by document ID, for the documents this reader may open. A deleted one has none."""
    ids = {p["document_id"] for r in records for p in r["passages"] if p["document_id"]}
    rows = await ctx.conn.execute(
        text("SELECT document_id, title FROM documents WHERE org_id = :o AND document_id = ANY(:ids)"),
        {"o": ctx.org, "ids": [UUID(i) for i in ids]},
    )
    return {str(r.document_id): r.title for r in rows if r.title}


async def _passages(ctx: RequestContext, record: dict[str, Any]) -> dict[str, shapes.PassageText]:
    rows = await ctx.conn.execute(
        text("SELECT chunk_id, text, context FROM chunks WHERE org_id = :o AND chunk_id = ANY(:ids)"),
        {"o": ctx.org, "ids": [p["chunk_id"] for p in record["passages"]]},
    )
    chunks = {r.chunk_id: r for r in rows}
    titles = await _titles(ctx, [record])
    out = {}
    for passage in record["passages"]:
        chunk = chunks.get(passage["chunk_id"])
        # Shown only if it is still the text the answer was given. An empty reference means it was removed.
        if chunk is not None and hashlib.sha256(chunk.text.encode()).hexdigest() != passage["text_ref"]:
            chunk = None
        out[passage["chunk_id"]] = shapes.PassageText(
            text=None if chunk is None else chunk.text,
            title=titles.get(passage["document_id"]),
            context="" if chunk is None else chunk.context,
        )
    return out


async def _content(texts: Texts, record: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    answer, prompt = record["answer"], record["prompt"]
    return await asyncio.gather(
        texts.read("artifact", record["question_ref"]),
        texts.read("artifact", answer and answer["text_ref"]),
        texts.read("prompt", prompt and prompt["text_ref"]),
    )


async def _marking(
    ctx: RequestContext, domain_id: UUID, record: dict[str, Any], question: str | None, answer: str | None
) -> shapes.Marking | None:
    """How code marks this answer against its test question's key. None when it can't be said."""
    if record["question_id"] is None or authorize(ctx.subject, "eval.read", domain_id) is Level.NO:
        return None
    body = (
        await ctx.conn.execute(
            text(
                "SELECT q.body FROM test_questions q WHERE q.org_id = :o AND q.domain_id = :d "  # noqa: S608
                f"AND q.question_id = :q AND {QUESTION_IS_READABLE}"
            ),
            {"o": ctx.org, "d": domain_id, "q": record["question_id"]},
        )
    ).scalar()
    text_was_lost = answer is None and record["answer"] is not None
    if body is None or question is None or text_was_lost:
        return None
    try:
        key = parse_key(body["key"])
        verdict = check(key, record["outcome"], answer or "", question)
    except KeyError, ValidationError:
        log.error("a test question's key can't be read: %s", record["question_id"])
        return None
    # Where the run that asked it says the evidence was lost. An answer asked outside a run has none.
    lost_at = None
    if record["run_id"] is not None:
        lost_at = (
            await ctx.conn.execute(
                text(
                    "SELECT lost_at FROM question_results WHERE org_id = :o AND run_id = :r AND trace_id = :t LIMIT 1"
                ),
                {"o": ctx.org, "r": UUID(record["run_id"]), "t": UUID(record["trace_id"])},
            )
        ).scalar()
    return shapes.Marking(
        question_id=record["question_id"],
        expected=verdict.expected,
        should_refuse=key.type == "refusal",
        verdict=verdict.verdict.value,
        lost_at=lost_at,
    )


async def _usual(ctx: RequestContext, domain_id: UUID, row: Mapping[Any, Any]) -> shapes.Usual | None:
    # Someone who sees only some answers would get the typical of those, under the same name.
    if authorize(ctx.subject, "trace.read_all", domain_id) is not Level.FULL:
        return None
    before = analytics.Selection(
        row["started_at"] - USUAL_RANGE, row["started_at"], row["release_id"], None, ("live",)
    )
    records = await analytics.stored_records(
        ctx, domain_id, before, ("stages", "calls", "passages"), USUAL_MAX
    )

    def compute() -> shapes.Usual | None:
        items = analytics.observations(records)
        if len(items) < USUAL_MIN:
            return None

        def typical(name: str, scale: float) -> dict[str | None, shapes.Typical]:
            out = {}
            for found in measure(items, name, before.filter()):
                p50, p95 = found.value("p50"), found.value("p95")
                if p50 is not None and p95 is not None:
                    out[found.stage] = shapes.Typical(p50=p50 * scale, p95=p95 * scale)
            return out

        # The metrics give times in milliseconds; records and the screen use microseconds.
        total, cost = typical("time.total", 1000), typical("cost.answer", 1)
        return shapes.Usual(
            answers=len(items),
            total_us=total[None],
            cost_nano=cost[None],
            # Over the answers where something was scored.
            best_score=typical("score.best", 1).get(None),
            stages={stage: t for stage, t in typical("time.stage", 1000).items() if stage},
        )

    return await asyncio.to_thread(compute)


async def _experiments(ctx: RequestContext, domain_id: UUID, trace_id: UUID) -> list[shapes.Experiment]:
    rows = await ctx.conn.execute(
        text(
            "SELECT trace_id, outcome, record->'experiment'->'changed' AS changed FROM traces "
            "WHERE org_id = :o AND domain_id = :d AND kind = 'experiment' "
            "AND record->>'parent_trace_id' = :t ORDER BY started_at DESC, trace_id LIMIT 50"
        ),
        {"o": ctx.org, "d": domain_id, "t": str(trace_id)},
    )
    return [
        shapes.Experiment(
            trace_id=r.trace_id,
            outcome=r.outcome,
            changed="; ".join(f"{c['what']}: {c['detail']}" for c in r.changed or []),
        )
        for r in rows
    ]


def _times(record: dict[str, Any]) -> tuple[list[shapes.StageTime], int]:
    try:
        found = breakdown(parse_trace(record))
    except ValidationError:
        log.error("a stored trace can't be broken into stage times: %s", record.get("trace_id"))
        return [], record["total_us"]
    *stages, unexplained = found.rows
    # Recorded by the gateway, not worked out here. Left out means unknown, which isn't 0.
    waited = {(s["name"], s["start_us"]): s.get("waiting_us") for s in record["stages"]}
    return [
        shapes.StageTime(
            stage=r.stage,
            # Only the unexplained row, taken off above, has no times.
            start_us=r.start_us or 0,
            duration_us=r.duration_us or 0,
            charged_us=r.charged_us,
            waiting_us=waited.get((r.stage, r.start_us)),
            cost_nano=r.cost_nano,
        )
        for r in stages
    ], unexplained.charged_us


async def view(ctx: RequestContext, texts: Texts, domain_id: UUID, trace_id: UUID) -> shapes.TraceView:
    row = await stored(ctx, domain_id, trace_id)
    record = row["record"]
    question, answer, prompt = await _content(texts, record)
    numbers = await release_numbers(ctx, domain_id)
    release = release_ref(numbers, row["release_id"])
    live = await ctx.conn.execute(
        text("SELECT live_release FROM domain_traffic WHERE org_id = :o AND domain_id = :d"),
        {"o": ctx.org, "d": domain_id},
    )
    times, unexplained = _times(record)
    return shapes.TraceView(
        record=record,
        question=question,
        answer=answer,
        prompt=prompt,
        why=sentences(record["why"]),
        release=None
        if release is None
        else shapes.TracedRelease(**release.model_dump(), live_now=live.scalar() == release.release_id),
        asked_by=row["asked_by"],
        passages=await _passages(ctx, record),
        time=times,
        unexplained_us=unexplained,
        question_marking=await _marking(ctx, domain_id, record, question, answer),
        usual=await _usual(ctx, domain_id, row),
        experiments=await _experiments(ctx, domain_id, trace_id),
        parent=record.get("parent_trace_id"),
    )


async def export(ctx: RequestContext, texts: Texts, domain_id: UUID, trace_id: UUID) -> str:
    """The record with its texts. A text this reader can't have is null, never left out."""
    record = (await stored(ctx, domain_id, trace_id))["record"]
    question, answer, prompt = await _content(texts, record)
    passages = await _passages(ctx, record)
    return json.dumps(
        {
            "record": record,
            "question": question,
            "answer": answer,
            "prompt": prompt,
            "passages": {chunk: p.model_dump() for chunk, p in passages.items()},
            "why": [s.model_dump() for s in sentences(record["why"])],
        },
        indent=2,
    )
