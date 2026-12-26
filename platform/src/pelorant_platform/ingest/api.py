"""Documents, deletions and jobs. Releases are in `releases/api.py`; both hang off this router."""

import hashlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID, uuid7

from fastapi import APIRouter, Depends, Query, Request, Response

from pelorant_platform.core import audit, jobs
from pelorant_platform.core.app import Auth, Caller
from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import AppError, Conflict, Invalid, NotFound
from pelorant_platform.files.store import ObjectStore
from pelorant_platform.parse.run import ParseFailed, render_page
from pelorant_platform.parse.sniff import Refused, sniff
from pelorant_platform.parse.text import DOCX, MARKDOWN, PARSER, PDF, TEXT
from pelorant_platform.store.vectors import Tenant, Vectors

from . import schemas
from .chunk import MAX_TOKENS, chunker_id
from .db import ALIVE, Record, lock_domain, lock_files, one, run
from .models import ModelFailed, ModelLayer
from .multipart import TooLarge, read_form

router = APIRouter()
DOMAIN = "/organisations/{org_id}/domains/{domain_id}"


@dataclass
class Deps:
    store: ObjectStore
    vectors: Vectors
    models: ModelLayer


def _deps(request: Request) -> Deps:
    """Made at first use, so describing the API needs no secret."""
    state = request.app.state
    if not hasattr(state, "ingest"):
        settings = state.services.settings
        state.ingest = Deps(
            ObjectStore(settings),
            Vectors.from_env(settings.secret("qdrant_key")),
            ModelLayer.from_env(settings),
        )
    deps: Deps = state.ingest
    return deps


Needs = Annotated[Deps, Depends(_deps)]


def uid(value: str) -> UUID:
    # A malformed ID names nothing, and must look exactly like one that names nothing.
    try:
        return UUID(value)
    except ValueError as error:
        raise NotFound from error


@asynccontextmanager
async def in_domain(
    caller: Caller, org_id: str, domain_id: str, action: str
) -> AsyncIterator[tuple[RequestContext, Tenant]]:
    async with caller.context(org_id) as ctx:
        domain = uid(domain_id)
        await ctx.require_domain(action, domain)
        yield ctx, Tenant(ctx.org, domain)


# Listing ---------------------------------------------------------------------


@router.get(DOMAIN + "/access-groups")
async def list_access_groups(org_id: str, domain_id: str, caller: Auth) -> list[schemas.GroupRef]:
    """The groups an uploader can choose from. Who is in them stays with the organisation's admins."""
    async with in_domain(caller, org_id, domain_id, "document.upload") as (ctx, _):
        rows = await run(
            ctx.conn, "SELECT group_id, name FROM groups WHERE org_id = :o ORDER BY name, group_id", o=ctx.org
        )
    return [schemas.GroupRef(group_id=r.group_id, name=r.name) for r in rows]


_STATE = (
    "CASE WHEN p.version IS NOT NULL THEN 'ready' WHEN j.state = 'failed' THEN 'failed' "
    "WHEN j.state = 'running' THEN 'parsing' ELSE 'waiting' END"
)
_VERSIONS = (
    "SELECT v.document_id, v.version, v.content_sha256, v.media_type, v.bytes, v.effective_from, v.effective_to, "  # noqa: S608
    f"v.created_at, {_STATE} AS state, j.error, p.pages, p.words, jsonb_array_length(coalesce(p.problems, '[]')) "
    "AS problems FROM document_versions v "
    "LEFT JOIN parsed_versions p ON p.org_id = v.org_id AND p.document_id = v.document_id "
    "AND p.version = v.version AND p.parser = :parser "
    "LEFT JOIN jobs j ON j.org_id = v.org_id AND j.dedupe_key = "
    "'parse:' || v.document_id || ':' || encode(sha256(convert_to(v.version, 'UTF8')), 'hex') "
    f"WHERE v.document_id = ANY(:ids) AND {ALIVE} ORDER BY v.created_at, v.version"
)
_DOCUMENTS = (
    "SELECT d.document_id, d.external_id, d.title, d.access_groups, d.created_at FROM documents d "
    "WHERE d.domain_id = :dm AND d.deleted_at IS NULL AND NOT EXISTS (SELECT 1 FROM tombstones t "
    "WHERE t.org_id = d.org_id AND t.document_id = d.document_id AND t.version IS NULL) "
    "AND (CAST(:id AS uuid) IS NULL OR d.document_id = :id) ORDER BY d.document_id DESC"
)


def current(versions: list[Record], today: date) -> Record:
    """The one in force today with the latest `effective_from`; on a tie, the one uploaded last."""
    in_force = [
        v
        for v in versions
        if v.effective_from <= today and (v.effective_to is None or v.effective_to >= today)
    ]
    return max(in_force, key=lambda v: (v.effective_from, v.created_at), default=None)


async def _rows(
    ctx: RequestContext, tenant: Tenant, document_id: UUID | None = None
) -> list[tuple[schemas.DocumentRow, list[Any]]]:
    documents = await run(ctx.conn, _DOCUMENTS, dm=tenant.domain_id, id=document_id)
    versions: dict[UUID, list[Any]] = {}
    for v in await run(ctx.conn, _VERSIONS, ids=[d.document_id for d in documents], parser=PARSER):
        versions.setdefault(v.document_id, []).append(v)
    names = {g.group_id: g.name for g in await run(ctx.conn, "SELECT group_id, name FROM groups")}
    live = {
        r[0]
        for r in await run(
            ctx.conn,
            "SELECT x ->> 'document_id' FROM domain_traffic t JOIN releases r ON r.org_id = t.org_id "
            "AND r.domain_id = t.domain_id AND r.release_id = t.live_release, "
            "jsonb_array_elements(r.manifest -> 'documents') x WHERE t.domain_id = :dm",
            dm=tenant.domain_id,
        )
    }
    out = []
    for d in documents:
        mine = versions.get(d.document_id, [])
        if not mine:
            continue
        newest, now = mine[-1], current(mine, datetime.now(UTC).date())
        out.append(
            (
                schemas.DocumentRow(
                    document_id=d.document_id,
                    external_id=d.external_id,
                    title=d.title,
                    state=newest.state,
                    current_version=now.version if now else None,
                    versions=len(mine),
                    pages=newest.pages,
                    words=newest.words,
                    problems=newest.problems,
                    updated_at=newest.created_at,
                    access_groups=[
                        schemas.GroupRef(group_id=g, name=names.get(g, "")) for g in d.access_groups
                    ],
                    in_live_release=str(d.document_id) in live,
                ),
                mine,
            )
        )
    return out


@router.get(DOMAIN + "/documents")
async def list_documents(
    org_id: str,
    domain_id: str,
    caller: Auth,
    q: str | None = None,
    state: schemas.DocumentState | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> schemas.Page[schemas.DocumentRow]:
    async with in_domain(caller, org_id, domain_id, "document.read") as (ctx, tenant):
        rows = [row for row, _ in await _rows(ctx, tenant)]
    after = uid(cursor) if cursor else None
    wanted = (q or "").casefold()
    rows = [
        r
        for r in rows
        if (after is None or r.document_id < after)
        and (state is None or r.state == state)
        and (wanted in r.title.casefold() or wanted in r.external_id.casefold())
    ]
    more = len(rows) > limit
    return schemas.Page(items=rows[:limit], next_cursor=str(rows[limit - 1].document_id) if more else None)


async def _detail(ctx: RequestContext, tenant: Tenant, document_id: UUID) -> schemas.DocumentDetail:
    found = await _rows(ctx, tenant, document_id)
    if not found:
        raise NotFound
    row, versions = found[0]
    history = []
    for v in versions:
        held = json.dumps([{"document_id": str(document_id), "version": v.version}])
        releases = await run(
            ctx.conn,
            "SELECT release_id, number FROM releases WHERE domain_id = :dm "
            "AND manifest -> 'documents' @> CAST(:held AS jsonb) ORDER BY number DESC",
            dm=tenant.domain_id,
            held=held,
        )
        used = await one(
            ctx.conn,
            "SELECT count(*) AS retrieved, count(*) FILTER (WHERE EXISTS (SELECT 1 FROM "
            "jsonb_array_elements(t.record -> 'claims') c, jsonb_array_elements(t.record -> 'passages') p "
            "WHERE p ->> 'document_id' = :d AND p ->> 'version' = :v AND (c -> 'passages') ? (p ->> 'chunk_id'))) "
            "AS cited FROM traces t WHERE t.domain_id = :dm AND t.kind = 'live' "
            "AND t.started_at > now() - interval '30 days' AND t.documents @> ARRAY[CAST(:d AS uuid)] "
            "AND EXISTS (SELECT 1 FROM jsonb_array_elements(t.record -> 'passages') p "
            "WHERE p ->> 'document_id' = :d AND p ->> 'version' = :v)",
            dm=tenant.domain_id,
            d=str(document_id),
            v=v.version,
        )
        history.append(
            schemas.VersionRow(
                version=v.version,
                content_sha256=v.content_sha256,
                media_type=v.media_type,
                bytes=v.bytes,
                effective_from=v.effective_from,
                effective_to=v.effective_to,
                created_at=v.created_at,
                state=v.state,
                error=v.error if v.state == "failed" else None,
                releases=[schemas.ReleaseRef(release_id=r.release_id, number=r.number) for r in releases],
                cited_30d=used.cited,
                retrieved_30d=used.retrieved,
            )
        )
    return schemas.DocumentDetail(**row.model_dump(), history=history[::-1])


@router.get(DOMAIN + "/documents/{document_id}")
async def get_document(org_id: str, domain_id: str, document_id: str, caller: Auth) -> schemas.DocumentDetail:
    async with in_domain(caller, org_id, domain_id, "document.read") as (ctx, tenant):
        return await _detail(ctx, tenant, uid(document_id))


# Upload ----------------------------------------------------------------------

_REFUSED = {
    "empty_file": "The file is empty.",
    "unsupported_type": "Upload a PDF, a Word file (.docx), Markdown or plain text in UTF-8.",
    "unpacks_too_large": "The file unpacks to more than is allowed. Split it into smaller documents.",
}


async def _groups_in_org(ctx: RequestContext, groups: list[UUID]) -> list[UUID]:
    wanted = sorted(set(groups))
    found = await run(
        ctx.conn, "SELECT group_id FROM groups WHERE org_id = :o AND group_id = ANY(:g)", o=ctx.org, g=wanted
    )
    if len(found) != len(wanted):
        raise Invalid("Choose access groups from this organisation.")
    return wanted


def _date(value: str | None, name: str) -> date | None:
    try:
        return None if value is None else date.fromisoformat(value)
    except ValueError as error:
        raise Invalid(f"Write {name} as a date, such as 2026-12-25.") from error


def _short(value: str | None, name: str) -> str | None:
    if value is not None and (len(value) > 200 or any(ord(c) < 32 for c in value)):
        raise Invalid(f"{name} must be at most 200 characters, on one line.")
    return value


async def _enqueue_parse(ctx: RequestContext, tenant: Tenant, document_id: UUID, version: str) -> UUID:
    return await jobs.enqueue(
        ctx.conn,
        org_id=ctx.org,
        kind="document.parse",
        payload={"domain_id": tenant.domain_id, "document_id": document_id},
        dedupe_key=f"parse:{document_id}:{hashlib.sha256(version.encode()).hexdigest()}",
    )


@router.post(DOMAIN + "/documents", status_code=202)
async def upload(
    org_id: str, domain_id: str, request: Request, response: Response, caller: Auth, deps: Needs
) -> schemas.Uploaded:
    # Permission first, so nobody without it can make us read 50 MB.
    async with in_domain(caller, org_id, domain_id, "document.upload"):
        pass
    form = await read_form(request.headers.get("content-type", ""), request.stream())
    if form.file is None:
        raise Invalid("Choose a file to upload.")
    try:
        media_type = sniff(form.file, form.filename)
    except Refused as error:
        if error.code == "too_large":
            raise TooLarge from error
        raise AppError(_REFUSED[error.code], code=error.code) from error
    name = form.filename.replace("\\", "/").rsplit("/", 1)[-1]
    external_id = _short(form.first("external_id") or name[:200] or None, "external_id")
    if external_id is None:
        raise Invalid("Give the file a name or an external_id.")
    title = _short(form.first("title"), "title")
    version = _short(form.first("version"), "version")
    starts = _date(form.first("effective_from"), "effective_from") or datetime.now(UTC).date()
    ends = _date(form.first("effective_to"), "effective_to")
    if ends and ends < starts:
        raise Invalid("effective_to is before effective_from.")
    try:
        groups = [UUID(g) for g in form.fields.get("access_groups", []) if g]
    except ValueError as error:
        raise Invalid("Choose access groups from this organisation.") from error
    if not groups:
        raise Invalid("Choose at least one access group that may read this document.")
    sha = hashlib.sha256(form.file).hexdigest()

    async with in_domain(caller, org_id, domain_id, "document.upload") as (ctx, tenant):
        groups = await _groups_in_org(ctx, groups)
        # One upload of an ID at a time, and none while a purge is removing unused files.
        await lock_files(ctx.conn, ctx.org)
        document = await one(
            ctx.conn,
            "SELECT document_id, access_groups, EXISTS (SELECT 1 FROM tombstones t WHERE t.document_id = "
            "d.document_id AND t.version IS NULL) AS gone FROM documents d WHERE domain_id = :dm AND external_id = :e",
            dm=tenant.domain_id,
            e=external_id,
        )
        if document is None:
            document_id = uuid7()
            versions: list[Any] = []
            await run(
                ctx.conn,
                "INSERT INTO documents (org_id, document_id, domain_id, external_id, title, family, access_groups) "
                "VALUES (:o, :d, :dm, :e, :t, :e, :g)",
                o=ctx.org,
                d=document_id,
                dm=tenant.domain_id,
                e=external_id,
                t=title or name.rsplit(".", 1)[0] or external_id,
                g=groups,
            )
        else:
            if document.gone:
                raise Conflict(
                    "That document is being deleted. Wait for the deletion to finish, then upload again."
                )
            if sorted(document.access_groups) != groups:
                raise Conflict(
                    "This document has other access groups. Change its access first, or send the same groups."
                )
            document_id = document.document_id
            versions = await run(
                ctx.conn,
                f"SELECT v.version, v.content_sha256, v.effective_from, v.effective_to, v.created_at, {ALIVE} AS alive "  # noqa: S608
                "FROM document_versions v WHERE v.document_id = :d ORDER BY v.created_at",
                d=document_id,
            )
        alive = [v for v in versions if v.alive]
        now = current(alive, datetime.now(UTC).date()) or (alive[-1] if alive else None)
        if now is not None and now.content_sha256 == sha and version in (None, now.version):
            parsed = await one(
                ctx.conn,
                "SELECT 1 FROM parsed_versions WHERE document_id = :d AND version = :v AND parser = :p",
                d=document_id,
                v=now.version,
                p=PARSER,
            )
            # The same bytes again is also how a failed or abandoned parse is started once more.
            job_id = None if parsed else await _enqueue_parse(ctx, tenant, document_id, now.version)
            response.status_code = 200
            return schemas.Uploaded(
                document_id=document_id, version=now.version, job_id=job_id, unchanged=True
            )
        taken = {v.version for v in versions}
        if version is None:
            version = str(max((int(v) for v in taken if v.isascii() and v.isdigit()), default=0) + 1)
        if version in taken:
            raise Conflict("That version already exists with other content. Use a new version name.")
        if document is not None and title:
            await run(
                ctx.conn, "UPDATE documents SET title = :t WHERE document_id = :d", t=title, d=document_id
            )
        await run(
            ctx.conn,
            "INSERT INTO document_versions (org_id, document_id, version, content_sha256, media_type, bytes, "
            "effective_from, effective_to) VALUES (:o, :d, :v, :sha, :m, :b, :f, :to)",
            o=ctx.org,
            d=document_id,
            v=version,
            sha=sha,
            m=media_type,
            b=len(form.file),
            f=starts,
            to=ends,
        )
        files = await deps.store.for_org(ctx.conn, ctx.org)
        await files.put("original", form.file)
        job_id = await _enqueue_parse(ctx, tenant, document_id, version)
        await audit.record(
            ctx.conn,
            org_id=ctx.org,
            actor_id=ctx.user_id,
            action="document.upload",
            object_kind="document",
            object_id=str(document_id),
            detail={"bytes": len(form.file)},
        )
    return schemas.Uploaded(document_id=document_id, version=version, job_id=job_id, unchanged=False)


# One version -----------------------------------------------------------------


async def _version(ctx: RequestContext, tenant: Tenant, document_id: str, version: str) -> Record:
    found = await one(
        ctx.conn,
        "SELECT d.document_id, d.title, v.version, v.content_sha256, v.media_type FROM documents d "  # noqa: S608
        "JOIN document_versions v ON v.org_id = d.org_id AND v.document_id = d.document_id "
        f"WHERE d.domain_id = :dm AND d.document_id = :d AND v.version = :v AND d.deleted_at IS NULL AND {ALIVE}",
        dm=tenant.domain_id,
        d=uid(document_id),
        v=version,
    )
    if found is None:
        raise NotFound
    return found


@router.get(DOMAIN + "/documents/{document_id}/versions/{version}")
async def parsed_view(
    org_id: str, domain_id: str, document_id: str, version: str, caller: Auth, deps: Needs
) -> schemas.ParsedView:
    async with in_domain(caller, org_id, domain_id, "document.read") as (ctx, tenant):
        found = await _version(ctx, tenant, document_id, version)
        parsed = await one(
            ctx.conn,
            "SELECT text_ref, layout_ref, problems FROM parsed_versions WHERE document_id = :d AND version = :v "
            "AND parser = :p",
            d=found.document_id,
            v=version,
            p=PARSER,
        )
        if parsed is None:
            raise NotFound
        rows = await run(
            ctx.conn,
            "SELECT chunk_id, ordinal, spans, page, tokens, context FROM chunks WHERE document_id = :d "
            "AND version = :v AND parser = :p AND chunker = :c ORDER BY ordinal",
            d=found.document_id,
            v=version,
            p=PARSER,
            c=chunker_id(MAX_TOKENS),
        )
        files = await deps.store.for_org(ctx.conn, ctx.org)
        said = (await files.get(parsed.text_ref)).decode()
        layout = json.loads(await files.get(parsed.layout_ref))
    return schemas.ParsedView(
        document_id=found.document_id,
        title=found.title,
        version=version,
        parser=PARSER,
        text=said,
        pages=layout["pages"],
        blocks=layout["blocks"],
        checks=layout["checks"],
        problems=parsed.problems,
        chunks=[schemas.ChunkView(**r._mapping) for r in rows],
    )


async def _original(
    caller: Caller, org_id: str, domain_id: str, document_id: str, version: str, deps: Deps
) -> tuple[Any, bytes]:
    async with in_domain(caller, org_id, domain_id, "document.read") as (ctx, tenant):
        found = await _version(ctx, tenant, document_id, version)
        files = await deps.store.for_org(ctx.conn, ctx.org)
        return found, await files.get(f"org/{ctx.org}/original/{found.content_sha256}")


@router.get(DOMAIN + "/documents/{document_id}/versions/{version}/pages/{page}.png")
async def page_image(
    org_id: str, domain_id: str, document_id: str, version: str, page: int, caller: Auth, deps: Needs
) -> Response:
    found, data = await _original(caller, org_id, domain_id, document_id, version, deps)
    try:
        image = await render_page(data, page) if found.media_type == PDF and page >= 1 else None
    except ParseFailed as error:
        raise AppError("This page can't be drawn. Download the original instead.", code=error.code) from error
    if image is None:
        raise NotFound
    return Response(
        image,
        media_type="image/png",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get(DOMAIN + "/documents/{document_id}/versions/{version}/original")
async def original(
    org_id: str, domain_id: str, document_id: str, version: str, caller: Auth, deps: Needs
) -> Response:
    found, data = await _original(caller, org_id, domain_id, document_id, version, deps)
    ending = {PDF: "pdf", DOCX: "docx", MARKDOWN: "md", TEXT: "txt"}.get(found.media_type, "bin")
    name = quote(f"{found.title[:100] or 'document'}.{ending}", safe="")
    # Always a download and never shown: an uploaded file is not to be trusted by a browser.
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename=\"document.{ending}\"; filename*=UTF-8''{name}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "no-store",
        },
    )


# Access ----------------------------------------------------------------------


async def _collections(ctx: RequestContext, tenant: Tenant) -> list[str]:
    rows = await run(
        ctx.conn, "SELECT DISTINCT collection FROM indexes WHERE domain_id = :dm", dm=tenant.domain_id
    )
    return [r.collection for r in rows]


async def _access_now(ctx: RequestContext, tenant: Tenant, document_id: UUID) -> list[UUID]:
    found = await one(
        ctx.conn,
        "SELECT access_groups FROM documents d WHERE domain_id = :dm AND document_id = :d AND deleted_at IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.document_id = d.document_id AND t.version IS NULL)",
        dm=tenant.domain_id,
        d=document_id,
    )
    if found is None:
        raise NotFound
    groups: list[UUID] = found.access_groups
    return groups


@router.put(DOMAIN + "/documents/{document_id}/access")
async def set_access(
    org_id: str, domain_id: str, document_id: str, body: schemas.AccessChange, caller: Auth, deps: Needs
) -> schemas.DocumentDetail:
    document = uid(document_id)
    # Search is narrowed before the change is saved and widened only after it,
    # so it is never wider than the database, even if we stop half way.
    async with in_domain(caller, org_id, domain_id, "document.set_access") as (ctx, tenant):
        await lock_domain(ctx.conn, ctx.org, tenant.domain_id)
        old = await _access_now(ctx, tenant, document)
        new = await _groups_in_org(ctx, body.access_groups)
        for collection in await _collections(ctx, tenant):
            await deps.vectors.set_access(tenant, collection, document, sorted(set(old) & set(new)))
        await run(
            ctx.conn, "UPDATE documents SET access_groups = :g WHERE document_id = :d", g=new, d=document
        )
        await audit.record(
            ctx.conn,
            org_id=ctx.org,
            actor_id=ctx.user_id,
            action="document.set_access",
            object_kind="document",
            object_id=document_id,
            detail={"groups": len(new)},
        )
    async with in_domain(caller, org_id, domain_id, "document.set_access") as (ctx, tenant):
        await lock_domain(ctx.conn, ctx.org, tenant.domain_id)
        now = await _access_now(ctx, tenant, document)
        for collection in await _collections(ctx, tenant):
            await deps.vectors.set_access(tenant, collection, document, now)
        return await _detail(ctx, tenant, document)


# Deletion --------------------------------------------------------------------


def _deletion(row: Record) -> schemas.Deletion:
    return schemas.Deletion(
        deletion_id=row.tombstone_id,
        document_id=row.document_id,
        version=row.version,
        reason=row.reason,
        requested_at=row.created_at,
        purged_at=row.purged_at,
        removed=row.removed if row.purged_at else None,
    )


@router.delete(DOMAIN + "/documents/{document_id}", status_code=202)
async def delete_document(
    org_id: str,
    domain_id: str,
    document_id: str,
    body: schemas.DeleteRequest,
    caller: Auth,
    version: str | None = None,
) -> schemas.Deletion:
    document, deletion = uid(document_id), uuid7()
    async with in_domain(caller, org_id, domain_id, "document.delete") as (ctx, tenant):
        await _access_now(ctx, tenant, document)  # 404 unless it is there and not already deleted
        if version is not None:
            alive = [
                r.version
                for r in await run(
                    ctx.conn,
                    f"SELECT v.version FROM document_versions v WHERE v.document_id = :d AND {ALIVE}",  # noqa: S608
                    d=document,
                )
            ]
            if version not in alive:
                raise NotFound
            if len(alive) == 1:
                version = None  # a document with no versions left is deleted
        await run(
            ctx.conn,
            "INSERT INTO tombstones (org_id, tombstone_id, domain_id, document_id, version, reason, created_by) "
            "VALUES (:o, :t, :dm, :d, :v, :r, :by)",
            o=ctx.org,
            t=deletion,
            dm=tenant.domain_id,
            d=document,
            v=version,
            r=body.reason,
            by=ctx.user_id,
        )
        # Row security lets only an organisation admin do this; for a domain owner the purge does.
        # Answers are blocked by the tombstone itself, from this transaction on.
        await run(
            ctx.conn, "UPDATE orgs SET tombstone_version = tombstone_version + 1 WHERE org_id = :o", o=ctx.org
        )
        listed = {"document_id": str(document)} | ({} if version is None else {"version": version})
        await run(
            ctx.conn,
            "UPDATE releases SET amended_at = now() WHERE domain_id = :dm "
            "AND manifest -> 'documents' @> CAST(:held AS jsonb)",
            dm=tenant.domain_id,
            held=json.dumps([listed]),
        )
        await jobs.enqueue(
            ctx.conn,
            org_id=ctx.org,
            kind="document.purge",
            payload={"domain_id": tenant.domain_id, "document_id": document, "tombstone_id": deletion},
            # A purge must finish in the end, so it is retried for as long as it takes.
            dedupe_key=f"purge:{deletion}",
            max_attempts=10_000,
        )
        await audit.record(
            ctx.conn,
            org_id=ctx.org,
            actor_id=ctx.user_id,
            action="document.delete",
            object_kind="document",
            object_id=document_id,
            detail={"whole": version is None},
        )
        return _deletion(await one(ctx.conn, "SELECT * FROM tombstones WHERE tombstone_id = :t", t=deletion))


@router.get(DOMAIN + "/deletions")
async def deletions(org_id: str, domain_id: str, caller: Auth) -> list[schemas.Deletion]:
    async with in_domain(caller, org_id, domain_id, "document.delete") as (ctx, tenant):
        rows = await run(
            ctx.conn,
            "SELECT * FROM tombstones WHERE domain_id = :dm ORDER BY created_at DESC LIMIT 200",
            dm=tenant.domain_id,
        )
        return [_deletion(r) for r in rows]


# Jobs ------------------------------------------------------------------------

_JOBS = "SELECT job_id, kind, state, payload, progress, attempts, error, created_at, finished_at FROM jobs "


async def _openable(ctx: RequestContext, rows: list[Record]) -> set[str]:
    """Which of the documents these jobs are about the reader can open."""
    wanted = [r.payload["document_id"] for r in rows if r.payload.get("document_id")]
    if not wanted:
        return set()
    found = await run(
        ctx.conn,
        "SELECT document_id FROM documents WHERE org_id = :o AND document_id = ANY(:ids)",
        o=ctx.org,
        ids=[UUID(d) for d in wanted],
    )
    return {str(r.document_id) for r in found}


def _job(row: Record, openable: set[str]) -> schemas.Job:
    payload = row.payload
    # A job about a document the reader can't open doesn't say which one.
    if document := payload.get("document_id"):
        subject = document if document in openable else None
    else:
        subject = payload.get("index_id") or payload.get("run_id")
    return schemas.Job(
        job_id=row.job_id,
        kind=row.kind,
        state=row.state,
        subject_id=subject,
        progress=row.progress or None,
        attempts=row.attempts,
        error=row.error,
        created_at=row.created_at,
        finished_at=row.finished_at,
    )


@router.get(DOMAIN + "/jobs")
async def list_jobs(org_id: str, domain_id: str, caller: Auth, active: bool = False) -> list[schemas.Job]:
    async with in_domain(caller, org_id, domain_id, "eval.read") as (ctx, tenant):
        rows = await run(
            ctx.conn,
            _JOBS + "WHERE org_id = :o AND payload ->> 'domain_id' = :dm "
            "AND (NOT :active OR state IN ('queued', 'running')) ORDER BY created_at DESC, job_id LIMIT 200",
            o=ctx.org,
            dm=str(tenant.domain_id),
            active=active,
        )
        openable = await _openable(ctx, rows)
        return [_job(r, openable) for r in rows]


@router.get("/organisations/{org_id}/jobs/{job_id}")
async def get_job(org_id: str, job_id: str, caller: Auth) -> schemas.Job:
    async with caller.context(org_id) as ctx:
        row = await one(ctx.conn, _JOBS + "WHERE org_id = :o AND job_id = :j", o=ctx.org, j=uid(job_id))
        if row is None or "domain_id" not in row.payload:
            raise NotFound
        try:
            await ctx.require_domain("eval.read", UUID(row.payload["domain_id"]))
        except AppError as error:
            raise NotFound from error
        return _job(row, await _openable(ctx, [row]))


class ModelUnavailable(AppError):
    status = 503
    message = "The model layer didn't answer. Try again shortly."


def model_error(error: ModelFailed) -> AppError:
    return ModelUnavailable(code=error.code)
