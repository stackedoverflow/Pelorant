"""The read routes. Each finishes its transaction before the response is sent."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response

from pelorant_platform.core import audit
from pelorant_platform.core.app import Auth, _uuid

from . import analytics, answers, compare, models, overview, refusal_line, runs, shapes, trace
from .common import Texts, answer_reader

router = APIRouter()
_DOMAIN = "/organisations/{org_id}/domains/{domain_id}"
Limit = Annotated[int, Query(ge=1, le=200)]
Text = Annotated[str | None, Query(max_length=200)]
Outcome = Literal["answered", "refused", "incomplete", "access_removed", "error"]
Kind = Literal["live", "shadow", "eval", "replay", "experiment"]
Role = Literal["live", "candidate", "none"]


@router.get("/organisations/{org_id}/overview")
async def read_overview(org_id: str, caller: Auth) -> list[shapes.DomainOverview]:
    async with caller.context(org_id) as ctx:
        return await overview.overview(ctx)


@router.get("/organisations/{org_id}/models")
async def read_models(org_id: str, caller: Auth) -> shapes.Models:
    async with caller.context(org_id) as ctx:
        return await models.models(ctx, caller.services.settings)


@router.get(f"{_DOMAIN}/answers")
async def read_answers(
    org_id: str,
    domain_id: str,
    caller: Auth,
    outcome: Outcome | Literal["broken"] | None = None,
    kind: Kind | None = None,
    role: Role | None = None,
    release: Text = None,
    degraded: bool | None = None,
    complete: bool | None = None,
    lost: shapes.LostAt | None = None,
    stage: Text = None,
    document: UUID | None = None,
    run: UUID | None = None,
    session: UUID | None = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    slower_than_ms: Annotated[int | None, Query(ge=0, le=10**12)] = None,
    costlier_than_nano: Annotated[int | None, Query(ge=0, le=10**18)] = None,
    why: Text = None,
    q: Text = None,
    sort: answers.Sort = "newest",
    cursor: Annotated[str | None, Query(max_length=300)] = None,
    limit: Limit = 50,
) -> shapes.AnswerPage:
    wanted = answers.Wanted(
        outcome, kind, role, release, degraded, complete, stage, document, run, session,
        from_, to, slower_than_ms, costlier_than_nano, why, lost,
    )  # fmt: skip
    async with caller.context(org_id) as ctx:
        domain = _uuid(domain_id)
        await answer_reader(ctx, domain)
        if lost is not None:
            # Where evidence was lost is a result of an eval run.
            await ctx.require_domain("eval.read", domain)
        texts = await Texts.of(ctx, caller.services.settings)
        return await answers.list_answers(
            ctx, texts, domain, wanted, q=q, sort=sort, cursor=cursor, limit=limit
        )


@router.get(f"{_DOMAIN}/traces/{{trace_id}}")
async def read_trace(org_id: str, domain_id: str, trace_id: str, caller: Auth) -> shapes.TraceView:
    async with caller.context(org_id) as ctx:
        domain = _uuid(domain_id)
        await answer_reader(ctx, domain)
        texts = await Texts.of(ctx, caller.services.settings)
        return await trace.view(ctx, texts, domain, _uuid(trace_id))


@router.get(f"{_DOMAIN}/traces/{{trace_id}}/compare", response_model_exclude_unset=True)
async def read_comparison(
    org_id: str, domain_id: str, trace_id: str, caller: Auth, with_: Annotated[str, Query(alias="with")]
) -> shapes.TraceComparison:
    async with caller.context(org_id) as ctx:
        domain = _uuid(domain_id)
        await answer_reader(ctx, domain)
        texts = await Texts.of(ctx, caller.services.settings)
        return await compare.compare(ctx, texts, domain, _uuid(trace_id), _uuid(with_))


@router.get(f"{_DOMAIN}/traces/{{trace_id}}/export")
async def export_trace(org_id: str, domain_id: str, trace_id: str, caller: Auth) -> Response:
    async with caller.context(org_id) as ctx:
        domain, wanted = _uuid(domain_id), _uuid(trace_id)
        await ctx.require_domain("domain.read", domain)
        await ctx.require("trace.export", domain)
        texts = await Texts.of(ctx, caller.services.settings)
        body = await trace.export(ctx, texts, domain, wanted)
        await audit.record(
            ctx.conn,
            org_id=ctx.org,
            actor_id=ctx.user_id,
            action="trace.export",
            object_kind="trace",
            object_id=str(wanted),
            grant_id=ctx.grant_id,
        )
    return Response(
        body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="trace-{wanted}.json"'},
    )


@router.get(f"{_DOMAIN}/analytics")
async def read_analytics(
    org_id: str,
    domain_id: str,
    caller: Auth,
    metric: Annotated[str, Query(max_length=60)],
    by: Literal["hour", "day"] = "day",
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    release: Text = None,
    role: Role | None = None,
    kind: Kind | None = None,
) -> shapes.Analytics:
    async with caller.context(org_id) as ctx:
        domain = _uuid(domain_id)
        await ctx.require_domain("domain.read", domain)
        # Numbers over everyone's answers, so only for people who review them.
        await ctx.require("trace.read_all", domain)
        return await analytics.analytics(
            ctx, domain, metric=metric, by=by, start=from_, end=to, release=release, role=role, kind=kind
        )


@router.get(f"{_DOMAIN}/runs", response_model_exclude_unset=True)
async def read_runs(org_id: str, domain_id: str, caller: Auth) -> list[shapes.RunRow]:
    async with caller.context(org_id) as ctx:
        domain = _uuid(domain_id)
        await ctx.require_domain("eval.read", domain)
        return await runs.run_rows(ctx, domain)


@router.get(f"{_DOMAIN}/runs/{{run_id}}")
async def read_report(org_id: str, domain_id: str, run_id: str, caller: Auth) -> dict[str, Any]:
    async with caller.context(org_id) as ctx:
        domain = _uuid(domain_id)
        await ctx.require_domain("eval.read", domain)
        return await runs.report(ctx, domain, _uuid(run_id))


@router.get(f"{_DOMAIN}/runs/{{run_id}}/refusal-line")
async def read_refusal_line(
    org_id: str, domain_id: str, run_id: str, caller: Auth
) -> refusal_line.RefusalReply:
    async with caller.context(org_id) as ctx:
        domain = _uuid(domain_id)
        await ctx.require_domain("eval.read", domain)
        texts = await Texts.of(ctx, caller.services.settings)
        return await refusal_line.read(ctx, texts, domain, _uuid(run_id))


@router.get(f"{_DOMAIN}/runs/{{run_id}}/questions")
async def read_run_questions(
    org_id: str,
    domain_id: str,
    run_id: str,
    caller: Auth,
    group: Annotated[str, Query(max_length=200)] = "all",
    change: Literal["fixed", "introduced", "still_failing", "still_right", "not_compared"] | None = None,
    lost: shapes.LostAt | None = None,
    cursor: Annotated[str | None, Query(max_length=20)] = None,
    limit: Limit = 50,
) -> dict[str, Any]:
    async with caller.context(org_id) as ctx:
        domain = _uuid(domain_id)
        await ctx.require_domain("eval.read", domain)
        texts = await Texts.of(ctx, caller.services.settings)
        return await runs.questions(
            ctx,
            texts,
            domain,
            _uuid(run_id),
            group=group,
            change=change,
            lost=lost,
            cursor=cursor,
            limit=limit,
        )
