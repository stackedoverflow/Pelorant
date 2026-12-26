"""Releases, promotion and rolling back."""

import asyncio
import json
from typing import Any, Literal
from uuid import UUID, uuid7

from fastapi import APIRouter, Request

from pelorant_platform.core import audit, jobs
from pelorant_platform.core.app import Auth
from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import AppError, Conflict, Invalid, NotFound
from pelorant_platform.ingest.api import DOMAIN, Deps, Needs, in_domain, model_error
from pelorant_platform.ingest.chunk import chunker_id
from pelorant_platform.ingest.db import Record, one, run
from pelorant_platform.ingest.models import Connection, ModelFailed
from pelorant_platform.ingest.schemas import ReleaseRef
from pelorant_platform.parse.text import PARSER
from pelorant_platform.runs import safety
from pelorant_platform.store.vectors import Tenant, collection_name

from . import manifest as manifests
from . import schemas

router = APIRouter()


async def _connections(deps: Deps) -> dict[str, Connection]:
    try:
        return await deps.models.connections()
    except ModelFailed as error:
        raise model_error(error) from error


async def _served_now(deps: Deps) -> dict[str, Connection] | None:
    """The models running now, or None when nobody can say. Rolling back must work in an outage."""
    try:
        async with asyncio.timeout(3):
            return await deps.models.connections()
    except ModelFailed, TimeoutError:
        return None


# How a manifest names each model, how the model layer does, and what to call it on screen.
MODEL_JOBS = (
    ("embedding", "embed", "embedding"),
    ("reranker", "rerank", "reranker"),
    ("generation", "answer", "answer"),
)


def _must_be_served(manifest: dict[str, Any], serving: dict[str, Connection]) -> None:
    """A release answers only with the models it was built with, so without them it refuses everything."""
    for part, job, name in MODEL_JOBS:
        pinned, now = manifest[part], serving.get(job)
        if part == "reranker" and "none" in (pinned["provider"], pinned["model"]):
            continue
        wanted = (pinned["provider"], pinned["model"], pinned["revision"])
        if now is None or (now.provider, now.model, now.revision) != wanted:
            running = "none is set up" if now is None else f"{now.model} is running"
            raise Conflict(
                f"That release needs the {name} model {pinned['model']}, but {running}. It couldn't answer "
                "anything. Ask whoever runs Pelorant to bring that model back, or build a new release.",
                code="models_changed",
            )


def _ref(by_id: dict[str, schemas.ReleaseRow], release_id: str | None) -> ReleaseRef | None:
    found = by_id.get(release_id or "")
    return None if found is None else ReleaseRef(release_id=found.release_id, number=found.number)


def _gated(change: Record) -> schemas.Gated | None:
    if change.change != "promote":
        return None
    if change.before.get("live_release") is None:
        return "first_release"
    return "passed" if change.decision_id else "without_gate"


async def _history(ctx: RequestContext, tenant: Tenant) -> list[Any]:
    return await run(
        ctx.conn,
        "SELECT h.*, u.name AS actor FROM traffic_history h LEFT JOIN users u ON u.user_id = h.actor_id "
        "WHERE h.domain_id = :dm ORDER BY h.at, h.change_id",
        dm=tenant.domain_id,
    )


async def _rows(ctx: RequestContext, tenant: Tenant) -> dict[str, schemas.ReleaseRow]:
    """Every release of the domain, newest first, with what it is doing now."""
    releases = await run(
        ctx.conn,
        "SELECT r.release_id, r.number, r.note, r.created_at, u.name AS created_by, r.index_id, i.state, "
        "i.chunks, j.job_id, j.state AS job_state, (SELECT count(DISTINCT x ->> 'document_id') FROM "
        "jsonb_array_elements(r.manifest -> 'documents') x) AS documents FROM releases r "
        "JOIN indexes i ON i.org_id = r.org_id AND i.domain_id = r.domain_id AND i.index_id = r.index_id "
        "LEFT JOIN users u ON u.user_id = r.created_by "
        "LEFT JOIN jobs j ON j.org_id = r.org_id AND j.dedupe_key = 'index:' || r.domain_id || ':' || r.index_id "
        "WHERE r.domain_id = :dm ORDER BY r.number DESC",
        dm=tenant.domain_id,
    )
    live = await one(
        ctx.conn, "SELECT live_release FROM domain_traffic WHERE domain_id = :dm", dm=tenant.domain_id
    )
    now = live.live_release if live else None
    history = await _history(ctx, tenant)
    out: dict[str, schemas.ReleaseRow] = {}
    for r in releases:
        became = [
            h for h in history if h.after.get("live_release") == r.release_id != h.before.get("live_release")
        ]
        left = [
            h for h in history if h.before.get("live_release") == r.release_id != h.after.get("live_release")
        ]
        state: schemas.ReleaseState
        if r.state == "ready":
            state = "live" if r.release_id == now else "retired" if became else "ready"
        else:
            # A job that died for good leaves the index "building"; the job says what happened.
            state = "failed" if r.state == "failed" or r.job_state == "failed" else "building"
        out[r.release_id] = schemas.ReleaseRow(
            release_id=r.release_id,
            number=r.number,
            note=r.note,
            state=state,
            created_at=r.created_at,
            created_by=r.created_by,
            documents=r.documents,
            passages=r.chunks,
            job_id=r.job_id,
            live_since=became[-1].at if became and r.release_id == now else None,
            live_until=left[-1].at if left and r.release_id != now else None,
            gated=_gated(became[-1]) if became else None,
        )
    return out


@router.get(DOMAIN + "/releases")
async def list_releases(org_id: str, domain_id: str, caller: Auth) -> list[schemas.ReleaseRow]:
    async with in_domain(caller, org_id, domain_id, "eval.read") as (ctx, tenant):
        return list((await _rows(ctx, tenant)).values())


# Draft and create ------------------------------------------------------------


async def _manifest_of(ctx: RequestContext, tenant: Tenant, release_id: str) -> dict[str, Any]:
    found = await one(
        ctx.conn,
        "SELECT manifest FROM releases WHERE domain_id = :dm AND release_id = :r",
        dm=tenant.domain_id,
        r=release_id,
    )
    if found is None:
        raise NotFound
    made: dict[str, Any] = found.manifest
    return made


async def _readable(ctx: RequestContext, tenant: Tenant) -> dict[str, str]:
    """The titles of the documents this reader can open. The database decides which those are."""
    rows = await run(
        ctx.conn, "SELECT document_id, title FROM documents WHERE domain_id = :dm", dm=tenant.domain_id
    )
    return {str(r.document_id): r.title for r in rows}


def _shown(manifest: dict[str, Any], titles: dict[str, str]) -> dict[str, Any]:
    """The manifest without the documents the reader can't open, which are only counted."""
    documents = [d for d in manifest["documents"] if d["document_id"] in titles]
    hidden = len({d["document_id"] for d in manifest["documents"]} - titles.keys())
    return manifest if not hidden else {**manifest, "documents": documents, "documents_hidden": hidden}


async def _changes(
    ctx: RequestContext, tenant: Tenant, before: dict[str, Any] | None, after: dict[str, Any]
) -> list[schemas.Change]:
    old_settings = manifests.flatten(before) if before else {}
    new_settings = manifests.flatten(after)
    changes = [
        schemas.Change(path=path, before=old_settings.get(path), after=new_settings.get(path))
        for path in sorted(old_settings.keys() | new_settings.keys())
        if old_settings.get(path) != new_settings.get(path)
    ]
    old = {(d["document_id"], d["version"]) for d in before["documents"]} if before else set()
    new = {(d["document_id"], d["version"]) for d in after["documents"]}
    titles = await _readable(ctx, tenant)
    hidden: set[str] = set()
    for document_id, version in sorted(old ^ new):
        if document_id not in titles:
            hidden.add(document_id)
            continue
        added = (document_id, version) in new
        changes.append(
            schemas.Change(
                path="documents",
                before=None if added else version,
                after=version if added else None,
                document=schemas.DocumentChange(
                    document_id=UUID(document_id), title=titles[document_id], version=version
                ),
            )
        )
    if hidden:
        changes.append(schemas.Change(path="documents_hidden", before=None, after=str(len(hidden))))
    return changes


async def _draft(
    ctx: RequestContext, tenant: Tenant, connections: dict[str, Connection], changes: dict[str, object]
) -> manifests.Draft:
    return await manifests.draft(ctx.conn, ctx.org, tenant.domain_id, connections, changes)


@router.get(DOMAIN + "/releases/draft")
async def read_draft(org_id: str, domain_id: str, caller: Auth, deps: Needs) -> schemas.Draft:
    connections = await _connections(deps)
    async with in_domain(caller, org_id, domain_id, "release.create") as (ctx, tenant):
        draft = await _draft(ctx, tenant, connections, {})
        made = draft.manifest
        live = await one(
            ctx.conn, "SELECT live_release FROM domain_traffic WHERE domain_id = :dm", dm=tenant.domain_id
        )
        rows = await _rows(ctx, tenant)
        before = await _manifest_of(ctx, tenant, live.live_release) if live and live.live_release else None
        embed = connections["embed"]
        waiting = await one(
            ctx.conn,
            "SELECT count(*) AS passages, coalesce(sum(tokens), 0) AS tokens, coalesce(sum(size), 0) AS size FROM "
            "(SELECT DISTINCT ON (c.content_sha256) c.tokens, octet_length(c.context) + octet_length(c.text) + 1 "
            "AS size FROM chunks c JOIN unnest(CAST(:docs AS uuid[]), CAST(:versions AS text[])) AS w(d, v) "
            "ON w.d = c.document_id AND w.v = c.version WHERE c.domain_id = :dm AND c.parser = :p "
            "AND c.chunker = :c AND NOT EXISTS (SELECT 1 FROM embeddings e WHERE e.org_id = c.org_id "
            "AND e.domain_id = c.domain_id AND e.model = :m AND e.input_sha256 = c.content_sha256)) x",
            docs=[UUID(d["document_id"]) for d in made["documents"]],
            versions=[d["version"] for d in made["documents"]],
            dm=tenant.domain_id,
            p=PARSER,
            c=chunker_id(made["chunker"]["max_tokens"]),
            m=embed.embedding_key,
        )
        return schemas.Draft(
            live=_ref(rows, live.live_release if live else None),
            changes=await _changes(ctx, tenant, before, made),
            documents=len({d["document_id"] for d in made["documents"]}),
            not_ready=[schemas.NotReady(**n) for n in draft.not_ready],
            settings=[
                schemas.SettingRow(
                    path=path,
                    value=value,
                    origin=origin,
                    low=None if (spec := manifests.SETTINGS[path]).choices else spec.low,
                    high=None if spec.choices else spec.high,
                    choices=list(spec.choices) or None,
                )
                for path, (value, origin) in draft.settings.items()
            ],
            # At most one token per byte, so this is a ceiling and not an estimate.
            to_embed=schemas.ToEmbed(
                passages=waiting.passages,
                tokens=waiting.tokens,
                highest_cost_nano=waiting.size * embed.input_price_nano or None
                if embed.input_price_nano
                else None,
            ),
        )


async def _lock_traffic(ctx: RequestContext, tenant: Tenant) -> Record:
    """The domain's traffic row, locked: one person at a time changes what serves."""
    await run(
        ctx.conn,
        "INSERT INTO domain_traffic (org_id, domain_id) VALUES (:o, :dm) ON CONFLICT DO NOTHING",
        o=ctx.org,
        dm=tenant.domain_id,
    )
    return await one(
        ctx.conn, "SELECT * FROM domain_traffic WHERE domain_id = :dm FOR UPDATE", dm=tenant.domain_id
    )


@router.post(DOMAIN + "/releases", status_code=202)
async def create_release(
    org_id: str, domain_id: str, body: schemas.NewRelease, caller: Auth, deps: Needs
) -> schemas.Release:
    connections = await _connections(deps)
    async with in_domain(caller, org_id, domain_id, "release.create") as (ctx, tenant):
        await _lock_traffic(ctx, tenant)
        draft = await _draft(ctx, tenant, connections, dict(body.changes or {}))
        made = draft.manifest
        if draft.not_ready:
            raise Conflict(
                f"{len(draft.not_ready)} documents aren't ready. Wait for them, or fix or delete the ones that failed.",
                code="documents_not_ready",
            )
        if not made["documents"]:
            raise Conflict("Upload a document first: there is nothing to release.", code="no_documents")
        if draft.lost_text:
            raise Conflict(
                "Some text is in no passage. Open the documents marked with that problem.",
                code="text_lost_in_chunks",
            )
        org = await one(ctx.conn, "SELECT local_models_only FROM orgs WHERE org_id = :o", o=ctx.org)
        if org.local_models_only and any(connections[job].hosted for job in ("answer", "embed", "rerank")):
            raise Conflict(
                "This organisation allows local models only, and a hosted one is set.",
                code="local_only_violation",
            )
        ids = manifests.ids(made)
        release_id = ids.release_id
        embedding = made["embedding"]
        index = await one(
            ctx.conn,
            "SELECT state FROM indexes WHERE domain_id = :dm AND index_id = :i",
            dm=tenant.domain_id,
            i=ids.index_id,
        )
        if index is None:
            await run(
                ctx.conn,
                "INSERT INTO indexes (org_id, domain_id, index_id, collection, state) "
                "VALUES (:o, :dm, :i, :c, 'building')",
                o=ctx.org,
                dm=tenant.domain_id,
                i=ids.index_id,
                c=collection_name(embedding["provider"], embedding["model"], embedding["dimensions"]),
            )
        existing = await one(
            ctx.conn,
            "SELECT 1 FROM releases WHERE domain_id = :dm AND release_id = :r",
            dm=tenant.domain_id,
            r=release_id,
        )
        if existing is None:
            prompt = made["prompt"]
            await run(
                ctx.conn,
                "INSERT INTO prompts (org_id, prompt_id, sha256, body) VALUES (:o, :p, :s, :b) ON CONFLICT DO NOTHING",
                o=ctx.org,
                p=prompt["prompt_id"],
                s=prompt["sha256"],
                b=manifests.prompt_body(),
            )
            stored = await one(
                ctx.conn,
                "SELECT sha256 FROM prompts WHERE org_id = :o AND prompt_id = :p",
                o=ctx.org,
                p=prompt["prompt_id"],
            )
            if stored.sha256 != prompt["sha256"]:
                raise Conflict(
                    "The answer prompt changed without a new name. Ask whoever runs Pelorant to rename it."
                )
            await run(
                ctx.conn,
                "INSERT INTO releases (org_id, domain_id, release_id, config_id, index_id, number, manifest, note, "
                "created_by) SELECT :o, :dm, :r, :cfg, :i, coalesce(max(number), 0) + 1, CAST(:m AS jsonb), :n, :by "
                "FROM releases WHERE domain_id = :dm",
                o=ctx.org,
                dm=tenant.domain_id,
                r=release_id,
                cfg=ids.config_id,
                i=ids.index_id,
                m=json.dumps(made),
                n=body.note,
                by=ctx.user_id,
            )
            await audit.record(
                ctx.conn,
                org_id=ctx.org,
                actor_id=ctx.user_id,
                action="release.create",
                object_kind="release",
                object_id=release_id,
            )
        if index is None or index.state != "ready":
            # A build that failed for good is queued again by the same call.
            await run(
                ctx.conn,
                "UPDATE indexes SET state = 'building' WHERE domain_id = :dm AND index_id = :i AND state = 'failed'",
                dm=tenant.domain_id,
                i=ids.index_id,
            )
            await jobs.enqueue(
                ctx.conn,
                org_id=ctx.org,
                kind="index.build",
                payload={"domain_id": tenant.domain_id, "index_id": ids.index_id},
                dedupe_key=f"index:{tenant.domain_id}:{ids.index_id}",
            )
        return await _detail(ctx, tenant, release_id, connections)


# One release -----------------------------------------------------------------


async def _detail(
    ctx: RequestContext, tenant: Tenant, release_id: str, connections: dict[str, Connection]
) -> schemas.Release:
    rows = await _rows(ctx, tenant)
    row = rows.get(release_id)
    if row is None:
        raise NotFound
    stored = await one(
        ctx.conn,
        "SELECT r.config_id, r.index_id, r.manifest, p.body FROM releases r JOIN prompts p ON p.org_id = r.org_id "
        "AND p.prompt_id = r.manifest -> 'prompt' ->> 'prompt_id' WHERE r.domain_id = :dm AND r.release_id = :r",
        dm=tenant.domain_id,
        r=release_id,
    )
    made = stored.manifest
    providers: list[schemas.Provider] = []
    jobs_and_parts: tuple[tuple[Literal["answer", "embed", "rerank"], str], ...] = (
        ("answer", "generation"),
        ("embed", "embedding"),
        ("rerank", "reranker"),
    )
    for job, part in jobs_and_parts:
        pinned, now = made[part], connections.get(job)
        same = now is not None and (now.provider, now.model) == (pinned["provider"], pinned["model"])
        # If what answered then isn't set now, say hosted: the cautious answer.
        providers.append(
            schemas.Provider(
                job=job,
                provider=pinned["provider"],
                model=pinned["model"],
                hosted=now.hosted if same and now else True,
            )
        )
    warnings: list[schemas.Warning] = []
    if made["refusal_threshold"] == manifests.NO_THRESHOLD:
        warnings.append("threshold_not_tuned")
    if any(p.hosted for p in providers):
        warnings.append("sends_text_to_hosted_model")
    if "unpinned" in (made[p]["revision"] for p in ("generation", "embedding", "reranker")):
        warnings.append("model_version_not_pinned")
    return schemas.Release(
        **row.model_dump(),
        config_id=stored.config_id,
        index_id=stored.index_id,
        manifest=_shown(made, await _readable(ctx, tenant)),
        prompt=schemas.Prompt(prompt_id=made["prompt"]["prompt_id"], body=stored.body),
        warnings=warnings,
        providers=providers,
    )


@router.get(DOMAIN + "/releases/{release_id}")
async def get_release(
    org_id: str, domain_id: str, release_id: str, caller: Auth, deps: Needs
) -> schemas.Release:
    connections = await _connections(deps)
    async with in_domain(caller, org_id, domain_id, "eval.read") as (ctx, tenant):
        return await _detail(ctx, tenant, release_id, connections)


@router.get(DOMAIN + "/releases/{release_id}/changes")
async def release_changes(
    org_id: str, domain_id: str, release_id: str, request: Request, caller: Auth
) -> list[schemas.Change]:
    async with in_domain(caller, org_id, domain_id, "eval.read") as (ctx, tenant):
        after = await _manifest_of(ctx, tenant, release_id)
        base = request.query_params.get("from")
        if base is None:
            history = await _history(ctx, tenant)
            before_it = [
                h.before.get("live_release")
                for h in history
                if h.after.get("live_release") == release_id != h.before.get("live_release")
            ]
            live = history[-1].after.get("live_release") if history else None
            base = before_it[-1] if before_it else live if live != release_id else None
        before = await _manifest_of(ctx, tenant, base) if base else None
        return await _changes(ctx, tenant, before, after)


# Traffic ---------------------------------------------------------------------


async def _traffic(ctx: RequestContext, tenant: Tenant) -> schemas.Traffic:
    rows = await _rows(ctx, tenant)
    now = await one(
        ctx.conn,
        "SELECT live_release, candidate_release, share_bp FROM domain_traffic WHERE domain_id = :dm",
        dm=tenant.domain_id,
    )
    history = [
        schemas.TrafficEntry.model_validate(
            {
                "change_id": h.change_id,
                "at": h.at,
                "actor": h.actor,
                "change": h.change,
                "gated": _gated(h),
                "reason": h.reason,
                "from": _ref(rows, h.before.get("live_release")),
                "to": _ref(rows, h.after.get("live_release")),
            }
        )
        for h in reversed(await _history(ctx, tenant))
    ]
    return schemas.Traffic(
        live=rows.get(now.live_release or "") if now else None,
        candidate=rows.get(now.candidate_release or "") if now else None,
        share_bp=now.share_bp if now else 0,
        history=history,
    )


@router.get(DOMAIN + "/traffic")
async def read_traffic(org_id: str, domain_id: str, caller: Auth) -> schemas.Traffic:
    async with in_domain(caller, org_id, domain_id, "eval.read") as (ctx, tenant):
        return await _traffic(ctx, tenant)


async def _make_live(
    ctx: RequestContext,
    tenant: Tenant,
    traffic: Record,
    release_id: str,
    change: str,
    decision_id: UUID | None,
    reason: str | None,
    serving: dict[str, Connection] | None,
) -> None:
    ready = await one(
        ctx.conn,
        "SELECT i.state, r.manifest FROM releases r JOIN indexes i ON i.org_id = r.org_id AND i.domain_id = r.domain_id "
        "AND i.index_id = r.index_id WHERE r.domain_id = :dm AND r.release_id = :r",
        dm=tenant.domain_id,
        r=release_id,
    )
    if ready is None:
        raise NotFound
    if ready.state != "ready":
        raise Conflict("That release isn't built yet. Wait for its index to finish.", code="not_built")
    if traffic.live_release == release_id:
        raise Conflict("That release is already live.", code="already_live")
    if serving is not None:
        _must_be_served(ready.manifest, serving)
    before = {
        "live_release": traffic.live_release,
        "candidate_release": traffic.candidate_release,
        "share_bp": traffic.share_bp,
    }
    after = dict(before, live_release=release_id)
    if traffic.candidate_release == release_id:
        after |= {"candidate_release": None, "share_bp": 0}
    await run(
        ctx.conn,
        "UPDATE domain_traffic SET live_release = :l, candidate_release = :c, share_bp = :s, "
        "experiment_id = CASE WHEN CAST(:c AS text) IS NULL THEN NULL ELSE experiment_id END, changed_at = now() "
        "WHERE domain_id = :dm",
        l=release_id,
        c=after["candidate_release"],
        s=after["share_bp"],
        dm=tenant.domain_id,
    )
    await run(
        ctx.conn,
        "INSERT INTO traffic_history (org_id, domain_id, change_id, at, actor_id, change, before, after, "
        "decision_id, reason) VALUES (:o, :dm, :id, clock_timestamp(), :by, :change, CAST(:before AS jsonb), "
        "CAST(:after AS jsonb), :decision, :reason)",
        o=ctx.org,
        dm=tenant.domain_id,
        id=uuid7(),
        by=ctx.user_id,
        change=change,
        before=json.dumps(before),
        after=json.dumps(after),
        decision=decision_id,
        reason=reason,
    )
    await audit.record(
        ctx.conn,
        org_id=ctx.org,
        actor_id=ctx.user_id,
        action=f"release.{change}",
        object_kind="release",
        object_id=release_id,
        detail={"gated": decision_id is not None, "models_checked": serving is not None},
    )


async def _says_promote(ctx: RequestContext, tenant: Tenant, decision_id: UUID, live: str, new: str) -> bool:
    """Only the newest decision of a run comparing exactly this pair counts."""
    found = await one(
        ctx.conn,
        "SELECT 1 FROM gate_decisions g JOIN eval_runs r ON r.org_id = g.org_id AND r.run_id = g.run_id "
        "WHERE g.decision_id = :x AND r.domain_id = :dm AND r.live_release = :live AND r.candidate_release = :new "
        "AND g.decision = 'promote' AND g.look = (SELECT max(look) FROM gate_decisions n "
        "WHERE n.org_id = g.org_id AND n.run_id = g.run_id)",
        x=decision_id,
        dm=tenant.domain_id,
        live=live,
        new=new,
    )
    return found is not None


@router.post(DOMAIN + "/releases/roll-back")
async def roll_back(
    org_id: str, domain_id: str, body: schemas.RollBack, caller: Auth, deps: Needs
) -> schemas.Traffic:
    serving = await _served_now(deps)
    async with in_domain(caller, org_id, domain_id, "release.roll_back") as (ctx, tenant):
        traffic = await _lock_traffic(ctx, tenant)
        if not any(h.after.get("live_release") == body.release_id for h in await _history(ctx, tenant)):
            raise Invalid("You can only roll back to a release that has been live before.")
        await _make_live(ctx, tenant, traffic, body.release_id, "roll_back", None, body.reason, serving)
        return await _traffic(ctx, tenant)


@router.post(DOMAIN + "/releases/{release_id}/promote")
async def promote(
    org_id: str, domain_id: str, release_id: str, body: schemas.Promote, caller: Auth, deps: Needs
) -> schemas.Traffic:
    serving = await _served_now(deps)
    async with in_domain(caller, org_id, domain_id, "release.promote") as (ctx, tenant):
        traffic = await _lock_traffic(ctx, tenant)
        live, decision, reason = traffic.live_release, None, None
        if live is not None:
            passed = body.decision_id is not None and await _says_promote(
                ctx, tenant, body.decision_id, live, release_id
            )
            # A safety suite can fail this code after the run that was decided on had ended.
            failed = passed and bool(await safety.failing(ctx.conn))
            if passed and not failed:
                decision = body.decision_id
            elif body.reason:
                reason = body.reason
            elif failed:
                raise Conflict(
                    "A safety check has failed for this version of Pelorant since the decision was made. "
                    "Fix it and run the comparison again, or give a reason to promote without the gate.",
                    code="check_failed_since",
                )
            else:
                raise AppError(
                    "No gate decision allows this. Run the comparison, or give a reason to promote without the gate.",
                    code="promotion_needs_gate",
                )
        await _make_live(ctx, tenant, traffic, release_id, "promote", decision, reason, serving)
        return await _traffic(ctx, tenant)
