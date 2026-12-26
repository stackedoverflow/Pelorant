"""One row per domain: what is live, what happened this week and what needs doing."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Row, text

from pelorant_platform.core import admin
from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import Forbidden
from pelorant_platform.core.permissions import Level, authorize

from . import shapes

WEEK = timedelta(days=7)
UNTUNED = -100_000_000
# Failures are "rising" with at least this many in the week, at least this share of its questions and
# twice the share of the week before.
RISING_MIN = 5
RISING_FACTOR = 2
RISING_SHARE = 0.02
# Most urgent first.
_URGENCY: tuple[shapes.NeedCode, ...] = (
    "access_alerts", "failures_rising", "index_failed", "documents_failed", "incomplete_traces",
    "no_documents", "no_release", "release_ready_to_promote", "content_newer_than_release",
    "threshold_not_tuned", "not_gated", "documents_processing", "index_building",
)  # fmt: skip

# A version's state as releases.md works it out: chunks stored, else what its parse job says.
_DOCUMENTS = """
WITH newest AS (
  SELECT DISTINCT ON (d.document_id) d.domain_id, d.document_id, v.version
  FROM documents d LEFT JOIN document_versions v ON v.org_id = d.org_id AND v.document_id = d.document_id
  WHERE d.org_id = :o AND d.deleted_at IS NULL ORDER BY d.document_id, v.created_at DESC),
state AS (
  SELECT n.domain_id,
    EXISTS (SELECT 1 FROM parsed_versions p WHERE p.org_id = :o AND p.document_id = n.document_id
            AND p.version = n.version AND p.problems <> '[]') AS problem,
    EXISTS (SELECT 1 FROM chunks c WHERE c.org_id = :o AND c.document_id = n.document_id AND c.version = n.version) AS ready,
    EXISTS (SELECT 1 FROM jobs j WHERE j.org_id = :o AND j.state = 'failed' AND j.dedupe_key =
            'parse:' || n.document_id || ':' || encode(sha256(convert_to(n.version, 'UTF8')), 'hex')) AS failed
  FROM newest n)
SELECT domain_id, count(*) AS documents, count(*) FILTER (WHERE problem) AS problems,
  count(*) FILTER (WHERE failed AND NOT ready) AS failed, count(*) FILTER (WHERE NOT failed AND NOT ready) AS processing
FROM state GROUP BY domain_id
"""

_WEEKS = """
SELECT
  count(*) FILTER (WHERE started_at >= :week) AS questions,
  count(*) FILTER (WHERE started_at >= :week AND outcome = 'answered') AS answered,
  count(*) FILTER (WHERE started_at >= :week AND outcome = 'refused') AS refused,
  count(*) FILTER (WHERE started_at >= :week AND outcome = 'incomplete') AS incomplete,
  count(*) FILTER (WHERE started_at >= :week AND outcome = 'error') AS failed,
  count(*) FILTER (WHERE started_at >= :week AND NOT complete) AS incomplete_traces,
  count(*) FILTER (WHERE started_at >= :week AND record->'why' @> '[{"code": "hidden_by_access"}]') AS alerts,
  count(*) FILTER (WHERE started_at < :week) AS questions_before,
  count(*) FILTER (WHERE started_at < :week AND outcome IN ('error', 'incomplete')) AS broken_before
FROM traces WHERE org_id = :o AND domain_id = :d AND kind = 'live' AND started_at >= :before
"""

# Content the live release doesn't hold, or holds and shouldn't: the two sets of versions differ.
_NEWER = """
WITH held AS (
  SELECT x->>'document_id' AS document_id, x->>'version' AS version
  FROM releases r, jsonb_array_elements(r.manifest->'documents') x
  WHERE r.org_id = :o AND r.domain_id = :d AND r.release_id = :r),
ready AS (
  SELECT d.document_id::text AS document_id, v.version FROM documents d
  JOIN document_versions v ON v.org_id = d.org_id AND v.document_id = d.document_id
  WHERE d.org_id = :o AND d.domain_id = :d AND d.deleted_at IS NULL
    AND EXISTS (SELECT 1 FROM chunks c WHERE c.org_id = :o AND c.document_id = v.document_id AND c.version = v.version))
SELECT count(*) FROM ((SELECT * FROM held EXCEPT SELECT * FROM ready) UNION ALL (SELECT * FROM ready EXCEPT SELECT * FROM held)) x
"""


async def _releases(
    ctx: RequestContext, domain_id: UUID, whole: bool
) -> tuple[shapes.ReleaseRef | None, list[tuple[shapes.NeedCode, int | None, str | None]]]:
    values = {"o": ctx.org, "d": domain_id}
    live_id = (
        await ctx.conn.execute(
            text("SELECT live_release FROM domain_traffic WHERE org_id = :o AND domain_id = :d"), values
        )
    ).scalar()
    rows = (
        await ctx.conn.execute(
            text(
                "SELECT r.release_id, r.number, i.state, (r.manifest->>'refusal_threshold')::bigint AS threshold "
                "FROM releases r JOIN indexes i ON i.org_id = r.org_id AND i.domain_id = r.domain_id "
                "AND i.index_id = r.index_id WHERE r.org_id = :o AND r.domain_id = :d ORDER BY r.number DESC"
            ),
            values,
        )
    ).all()
    history = (
        await ctx.conn.execute(
            text(
                "SELECT change, after->>'live_release' AS release_id, reason FROM traffic_history "
                "WHERE org_id = :o AND domain_id = :d ORDER BY at"
            ),
            values,
        )
    ).all()
    needs: list[tuple[shapes.NeedCode, int | None, str | None]] = []
    live = next((r for r in rows if r.release_id == live_id), None)
    if not rows:
        return None, [("no_release", None, None)]
    newest = rows[0]
    if newest.release_id != live_id and (live is None or newest.number > live.number):
        was_live = any(h.release_id == newest.release_id for h in history)
        if newest.state == "building":
            needs.append(("index_building", None, str(newest.number)))
        elif newest.state == "failed":
            needs.append(("index_failed", None, str(newest.number)))
        elif not was_live:
            needs.append(("release_ready_to_promote", None, str(newest.number)))
    if live is None:
        return None, needs
    if live.threshold == UNTUNED:
        needs.append(("threshold_not_tuned", None, str(live.number)))
    promoted = [h for h in history if h.change == "promote" and h.release_id == live_id]
    if promoted and promoted[-1].reason is not None:
        needs.append(("not_gated", None, str(live.number)))
    # Someone who can't open every document would count the ones hidden from them as changes.
    if whole:
        differ = (await ctx.conn.execute(text(_NEWER), {**values, "r": live_id})).scalar() or 0
        if differ:
            needs.append(("content_newer_than_release", differ, None))
    return shapes.ReleaseRef(release_id=live.release_id, number=live.number), needs


async def _domain(
    ctx: RequestContext, domain: Mapping[str, Any], documents: Row[Any] | None, whole: bool, now: datetime
) -> shapes.DomainOverview:
    domain_id = domain["domain_id"]
    week = (
        await ctx.conn.execute(
            text(_WEEKS), {"o": ctx.org, "d": domain_id, "week": now - WEEK, "before": now - 2 * WEEK}
        )
    ).one()
    live, needs = await _releases(ctx, domain_id, whole)
    if documents is None:
        needs.append(("no_documents", None, None))
    else:
        if documents.failed:
            needs.append(("documents_failed", documents.failed, None))
        if documents.processing:
            needs.append(("documents_processing", documents.processing, None))
    broken = week.failed + week.incomplete
    share_before = week.broken_before / week.questions_before if week.questions_before else 0
    if broken >= RISING_MIN and broken / week.questions >= max(RISING_SHARE, RISING_FACTOR * share_before):
        needs.append(("failures_rising", broken, None))
    if week.incomplete_traces:
        needs.append(("incomplete_traces", week.incomplete_traces, None))
    if week.alerts:
        needs.append(("access_alerts", week.alerts, None))
    needs.sort(key=lambda n: _URGENCY.index(n[0]))
    return shapes.DomainOverview(
        domain_id=domain_id,
        slug=domain["slug"],
        name=domain["name"],
        live=live,
        documents=0 if documents is None else documents.documents,
        documents_with_problems=0 if documents is None else documents.problems,
        last_7_days=shapes.WeekCounts(
            questions=week.questions,
            answered=week.answered,
            refused=week.refused,
            incomplete=week.incomplete,
            failed=week.failed,
            incomplete_traces=week.incomplete_traces,
        ),
        needs=[shapes.Need(code=c, count=n, subject=s) for c, n, s in needs],
    )


async def overview(ctx: RequestContext) -> list[shapes.DomainOverview]:
    """Domains whose answers the caller reviews. A member, who sees only their own, gets none."""
    domains = await admin.list_domains(ctx)
    if ctx.platform_admin:
        # Without a grant the database shows no content, and zeros would read as a quiet week.
        if ctx.grant_id is None:
            raise Forbidden
        await ctx.require("trace.read_all")
    documents = {r.domain_id: r for r in await ctx.conn.execute(text(_DOCUMENTS), {"o": ctx.org})}
    now = datetime.now(UTC)
    out = []
    for domain in domains:
        level = authorize(ctx.subject, "trace.read_all", domain["domain_id"])
        if level is not Level.NO:
            found = documents.get(domain["domain_id"])
            out.append(await _domain(ctx, domain, found, level is Level.FULL, now))
    return sorted(out, key=lambda d: (_URGENCY.index(d.needs[0].code) if d.needs else len(_URGENCY), d.slug))
