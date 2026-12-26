"""The list of answers: filtered and ordered in SQL on the columns made for it."""

import asyncio
import base64
import binascii
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pelorant_evals.metrics.text import split_lead
from sqlalchemy import text

from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import Invalid

from .common import KINDS, QUESTION_IS_READABLE, Texts, release_numbers, release_ref
from .shapes import AnswerPage, AnswerRow

SEARCH_LIMIT = 500
Sort = Literal["newest", "slowest", "costliest", "lowest_score"]

# The column to order by, its direction, and how a cursor's value is read back.
_SORTS: dict[str, tuple[str, str, str]] = {
    "newest": ("t.started_at", "DESC", "timestamptz"),
    "slowest": ("t.total_us", "DESC", "bigint"),
    "costliest": ("t.cost_nano", "DESC", "bigint"),
    # An answer without a score sorts after every scored one.
    # Written as traces_by_score is, so the index serves it.
    "lowest_score": ("coalesce(t.best_score, 2147483647)", "ASC", "bigint"),
}


@dataclass(frozen=True)
class Wanted:
    outcome: str | None = None
    kind: str | None = None
    role: str | None = None
    release: str | None = None
    degraded: bool | None = None
    complete: bool | None = None
    stage: str | None = None
    document: UUID | None = None
    run: UUID | None = None
    session: UUID | None = None
    from_: datetime | None = None
    to: datetime | None = None
    slower_than_ms: int | None = None
    costlier_than_nano: int | None = None
    why: str | None = None
    lost: str | None = None


_CLAUSES = {
    # "broken" is what the overview counts: no answer, or only part of one.
    "outcome": "(t.outcome = :outcome OR (:outcome = 'broken' AND t.outcome IN ('error', 'incomplete')))",
    "kind": "t.kind = :kind",
    "role": "t.role = :role",
    "release": "t.release_id = :release",
    "degraded": "t.degraded = :degraded",
    "complete": "t.complete = :complete",
    "stage": "t.slowest_stage = :stage",
    "document": "t.documents @> ARRAY[CAST(:document AS uuid)]",
    "run": "t.run_id = :run",
    "session": "t.session_id = :session",
    "from_": "t.started_at >= :from_",
    "to": "t.started_at < :to",
    "slower_than_ms": "t.total_us > CAST(:slower_than_ms AS bigint) * 1000",
    "costlier_than_nano": "t.cost_nano > :costlier_than_nano",
    "why": "t.record->'why' @> jsonb_build_array(jsonb_build_object('code', CAST(:why AS text)))",
    # A question whose sources the reader can't open would say where its evidence is.
    "lost": (
        "t.trace_id IN (SELECT r.trace_id FROM question_results r JOIN test_questions q ON q.org_id = r.org_id "  # noqa: S608
        "AND q.question_id = r.question_id WHERE r.org_id = :o AND q.domain_id = :d AND r.lost_at = :lost "
        f"AND {QUESTION_IS_READABLE})"
    ),
}


def _where(ctx: RequestContext, domain_id: UUID, wanted: Wanted) -> tuple[str, dict[str, Any]]:
    clauses = ["t.org_id = :o", "t.domain_id = :d"]
    values: dict[str, Any] = {"o": ctx.org, "d": domain_id}
    for name, clause in _CLAUSES.items():
        value = getattr(wanted, name)
        if value is not None:
            clauses.append(clause)
            values[name] = value
    return " AND ".join(clauses), values


def _encode(*parts: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(parts).encode()).decode()


def _decode(cursor: str, sort: str) -> list[Any]:
    try:
        name, *parts = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        if name != sort:
            raise ValueError
        if sort == "search":
            return [int(parts[0])]
        value, trace_id = parts
        key = datetime.fromisoformat(value) if sort == "newest" else int(value)
        if isinstance(key, int) and not 0 <= key < 2**62:
            raise ValueError
        return [key, UUID(trace_id)]
    except (ValueError, TypeError, binascii.Error) as error:
        raise Invalid("This cursor doesn't belong to this list. Start from the first page.") from error


async def _page_of_ids(
    ctx: RequestContext,
    where: str,
    values: dict[str, Any],
    sort: str,
    one_kind: bool,
    after: list[Any] | None,
    limit: int,
) -> list[tuple[UUID, Any]]:
    column, direction, kind_of_key = _SORTS[sort]
    if after is not None:
        beyond = "<" if direction == "DESC" else ">"
        key = f"CAST(:key AS {kind_of_key})"
        where += f" AND ({column} {beyond} {key} OR ({column} = {key} AND t.trace_id > :after_id))"
        values = {**values, "key": after[0], "after_id": after[1]}
    order = f"sort_key {direction}, trace_id LIMIT :n"
    select = f"SELECT t.trace_id, {column} AS sort_key FROM traces t WHERE {where}"  # noqa: S608
    if sort == "newest" and not one_kind:
        # traces_by_time starts with the kind, so each kind is read in order and the results merged.
        parts = [f"({select} AND t.kind = '{kind}' ORDER BY {order})" for kind in KINDS]
        sql = f"SELECT trace_id, sort_key FROM ({' UNION ALL '.join(parts)}) u ORDER BY {order}"  # noqa: S608
    else:
        sql = f"{select} ORDER BY {order}"
    rows = await ctx.conn.execute(text(sql), {**values, "n": limit})
    return [(r.trace_id, r.sort_key) for r in rows]


_ROWS = """
SELECT t.trace_id, t.started_at, t.outcome, t.kind, t.role, t.release_id, u.name AS asked_by,
  t.degraded, t.complete, t.total_us, t.first_token_us, t.cost_nano, t.slowest_stage,
  (SELECT count(*) FROM jsonb_array_elements(t.record->'passages') p WHERE p->>'fate' = 'cited') AS sources,
  jsonb_array_length(t.record->'claims') AS claims,
  (SELECT count(*) FROM jsonb_array_elements(t.record->'claims') c
     WHERE jsonb_path_exists(c, '$.checks[*] ? (@.result == "fail")')) AS claims_failed,
  t.best_score,
  t.record->>'cached_from' IS NOT NULL AS cached,
  coalesce(t.record->'amended' @> '[{"removed": "text_purged"}]', false) AS text_purged,
  t.record->>'question_ref' AS question_ref, t.record->'answer'->>'text_ref' AS answer_ref
FROM traces t LEFT JOIN users u ON u.org_id = t.org_id AND u.user_id = t.user_id
WHERE t.org_id = :o AND t.domain_id = :d AND t.trace_id = ANY(:ids)
"""


async def stored_rows(ctx: RequestContext, domain_id: UUID, ids: Sequence[UUID]) -> list[Mapping[Any, Any]]:
    """The rows for these traces, in the order asked for. One row security hides is left out."""
    found = await ctx.conn.execute(text(_ROWS), {"o": ctx.org, "d": domain_id, "ids": list(ids)})
    by_id = {r["trace_id"]: r for r in found.mappings()}
    return [by_id[i] for i in ids if i in by_id]


async def answer_rows(
    ctx: RequestContext, domain_id: UUID, rows: Sequence[Mapping[Any, Any]], texts: Texts
) -> list[AnswerRow]:
    numbers = await release_numbers(ctx, domain_id)
    questions, answers = await asyncio.gather(
        asyncio.gather(*(texts.read("artifact", r["question_ref"]) for r in rows)),
        asyncio.gather(*(texts.read("artifact", r["answer_ref"]) for r in rows)),
    )
    return [
        AnswerRow(
            **{k: v for k, v in row.items() if k not in ("release_id", "question_ref", "answer_ref")},
            release=release_ref(numbers, row["release_id"]),
            question=question,
            lead=None if answer is None else split_lead(answer)[0],
        )
        for row, question, answer in zip(rows, questions, answers, strict=True)
    ]


async def list_answers(
    ctx: RequestContext,
    texts: Texts,
    domain_id: UUID,
    wanted: Wanted,
    *,
    q: str | None,
    sort: Sort,
    cursor: str | None,
    limit: int,
) -> AnswerPage:
    where, values = _where(ctx, domain_id, wanted)
    if q:
        return await _search(ctx, texts, domain_id, where, values, q, sort, wanted, cursor, limit)
    after = None if cursor is None else _decode(cursor, sort)
    # One more than a page, to know whether there is a next one.
    found = await _page_of_ids(ctx, where, values, sort, wanted.kind is not None, after, limit + 1)
    total = (await ctx.conn.execute(text(f"SELECT count(*) FROM traces t WHERE {where}"), values)).scalar()  # noqa: S608
    page = found[:limit]
    next_cursor = None
    if len(found) > limit:
        last_id, key = page[-1]
        next_cursor = _encode(sort, key.isoformat() if isinstance(key, datetime) else int(key), str(last_id))
    rows = await stored_rows(ctx, domain_id, [i for i, _ in page])
    items = await answer_rows(ctx, domain_id, rows, texts)
    return AnswerPage(items=items, next_cursor=next_cursor, searched=None, total=total or 0)


async def _search(
    ctx: RequestContext,
    texts: Texts,
    domain_id: UUID,
    where: str,
    values: dict[str, Any],
    q: str,
    sort: Sort,
    wanted: Wanted,
    cursor: str | None,
    limit: int,
) -> AnswerPage:
    """Texts are encrypted, so only the newest matches of the other filters are opened and searched."""
    newest = await _page_of_ids(ctx, where, values, "newest", wanted.kind is not None, None, SEARCH_LIMIT)
    refs = await ctx.conn.execute(
        text(
            "SELECT trace_id, record->>'question_ref' AS question, record->'answer'->>'text_ref' AS answer "
            "FROM traces WHERE org_id = :o AND trace_id = ANY(:ids)"
        ),
        {"o": ctx.org, "ids": [i for i, _ in newest]},
    )
    needle = q.casefold()

    async def holds(question: str | None, answer: str | None) -> bool:
        both = await asyncio.gather(texts.read("artifact", question), texts.read("artifact", answer))
        return any(needle in found.casefold() for found in both if found is not None)

    refs_list = refs.all()
    hits = await asyncio.gather(*(holds(r.question, r.answer) for r in refs_list))
    matched = [r.trace_id for r, hit in zip(refs_list, hits, strict=True) if hit]
    column, direction, _ = _SORTS[sort]
    ordered = await ctx.conn.execute(
        text(
            f"SELECT t.trace_id FROM traces t WHERE t.org_id = :o AND t.trace_id = ANY(:ids) "  # noqa: S608
            f"ORDER BY {column} {direction}, t.trace_id"
        ),
        {"o": ctx.org, "ids": matched},
    )
    ids = list(ordered.scalars())
    start = 0 if cursor is None else max(0, _decode(cursor, "search")[0])
    rows = await stored_rows(ctx, domain_id, ids[start : start + limit])
    return AnswerPage(
        items=await answer_rows(ctx, domain_id, rows, texts),
        next_cursor=_encode("search", start + limit) if start + limit < len(ids) else None,
        searched=len(newest),
        total=len(ids),
    )
