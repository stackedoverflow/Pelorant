"""Removes a deleted document everywhere, then looks again (contracts/releases.md, Deletion).

Each step records what it is about to remove before removing it, so a killed purge that runs
again reports the same numbers and finishes what is left.
"""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from pelorant_platform.core.errors import NotFound
from pelorant_platform.files.store import Kind, ObjectStore

from .db import ALIVE, lock_domain, lock_files, lock_traces, one, run
from .work import JobFailed, Run

STEPS = ("index", "passages", "embeddings", "files", "traces", "tests", "check")


async def _record(job: Run, tombstone_id: UUID, what: str, count: int) -> None:
    async with job.session() as conn:
        await run(
            conn,
            "UPDATE tombstones SET removed = coalesce(removed, '{}') || jsonb_build_object(CAST(:w AS text), "
            "greatest(coalesce((removed ->> :w)::int, 0), CAST(:n AS int))) WHERE tombstone_id = :t",
            w=what,
            n=count,
            t=tombstone_id,
        )


def in_prompt(record: dict[str, Any], document_id: UUID, version: str | None) -> bool:
    return any(
        p["document_id"] == str(document_id)
        and (version is None or p["version"] == version)
        and p.get("prompt_position") is not None
        for p in record.get("passages", [])
    )


def references(record: dict[str, Any]) -> set[str]:
    """The hashes of the question, prompt and answer texts a record points at."""
    refs = {record.get("question_ref")}
    refs.add((record.get("prompt") or {}).get("text_ref"))
    refs.add((record.get("answer") or {}).get("text_ref"))
    return {r for r in refs if r}


def scrub(record: dict[str, Any], at: str) -> dict[str, Any]:
    record["question_ref"] = ""
    for part in ("prompt", "answer"):
        if record.get(part):
            record[part]["text_ref"] = ""
    for passage in record.get("passages", []):
        passage["matched_words"] = []
    for claim in record.get("claims", []):
        for check in claim.get("checks", []):
            check.pop("detail", None)
    amended = record.setdefault("amended", [])
    amended.append({"at": at, "reason": "document_deleted", "removed": "text_purged"})
    return record


async def _traces(conn: AsyncConnection, document_id: UUID) -> list[Any]:
    return await run(
        conn, "SELECT trace_id, record FROM traces WHERE documents @> ARRAY[CAST(:d AS uuid)]", d=document_id
    )


async def _keys(store: ObjectStore, org_id: UUID, kind: Kind) -> list[str]:
    """Every stored object of one kind for one organisation."""

    def read() -> list[str]:
        pages = store.client.get_paginator("list_objects_v2").paginate(
            Bucket=store.bucket, Prefix=f"org/{org_id}/{kind}/"
        )
        return [item["Key"] for page in pages for item in page.get("Contents", [])]

    return await asyncio.to_thread(read)


async def _questions(conn: AsyncConnection, domain_id: UUID, document_id: UUID) -> list[str]:
    """The test questions whose evidence is in the document."""
    rows = await run(
        conn,
        "SELECT question_id FROM test_questions WHERE domain_id = :dm AND documents @> ARRAY[CAST(:d AS uuid)]",
        dm=domain_id,
        d=document_id,
    )
    return [r.question_id for r in rows]


def quotes(bodies: list[dict[str, Any]], question_ids: set[str], external_id: str) -> bool:
    """Whether a stored test set can quote the document: it holds one of these questions, or
    one whose evidence or near miss names the document."""
    return any(
        body.get("question_id") in question_ids
        or any(e.get("doc_id") == external_id for e in body.get("evidence") or [])
        or (body.get("near_miss") or {}).get("doc_id") == external_id
        for body in bodies
    )


# Another domain's run keeps the same bytes, and that domain still has every question in them.
_HELD_ELSEWHERE = (
    "SELECT EXISTS (SELECT 1 FROM eval_runs r WHERE r.test_set_version = :v AND r.domain_id <> :dm "
    "AND NOT EXISTS (SELECT 1 FROM unnest(CAST(:ids AS text[])) AS i(question_id) WHERE NOT EXISTS "
    "(SELECT 1 FROM test_questions q WHERE q.org_id = r.org_id AND q.domain_id = r.domain_id "
    "AND q.question_id = i.question_id))) AS held"
)


async def _copies(job: Run, conn: AsyncConnection, question_ids: set[str], document_id: UUID) -> list[str]:
    """The stored test sets of this domain's runs that quote the document and are only ours to remove.

    A copy is named by its content, so two domains with the same questions share one file. It
    stays while the other domain has those questions, because it quotes that domain's document.
    """
    domain_id = job.tenant.domain_id
    external_id = (
        await one(conn, "SELECT external_id FROM documents WHERE document_id = :d", d=document_id)
    ).external_id
    found = []
    versions = await run(
        conn, "SELECT DISTINCT test_set_version FROM eval_runs WHERE domain_id = :dm", dm=domain_id
    )
    for row in versions:
        key = f"org/{job.tenant.org_id}/artifact/{row.test_set_version}"
        try:
            bodies = json.loads(await job.files.get(key))
        except NotFound:
            continue
        if not quotes(bodies, question_ids, external_id):
            continue
        ids = [body["question_id"] for body in bodies]
        if not (await one(conn, _HELD_ELSEWHERE, v=row.test_set_version, dm=domain_id, ids=ids)).held:
            found.append(key)
    return found


async def _remove_tests(job: Run, tombstone_id: UUID, document_id: UUID) -> None:
    org = job.tenant.org_id
    async with job.session() as conn:
        # A run being started or a set being imported holds this too, so neither slips past.
        await lock_files(conn, org)
        ids = await _questions(conn, job.tenant.domain_id, document_id)
        copies = await _copies(job, conn, set(ids), document_id)
        await _record(job, tombstone_id, "test_questions", len(ids))
        await _record(job, tombstone_id, "test_set_copies", len(copies))
        # Copies first: the rows are what says which copies hold these questions.
        for key in copies:
            await job.files.delete(key)
        if set(copies).intersection(await _keys(job.services.store, org, "artifact")):
            raise JobFailed("left_test_set_copies")
        await run(
            conn,
            "DELETE FROM test_questions WHERE domain_id = :dm AND question_id = ANY(:ids)",
            dm=job.tenant.domain_id,
            ids=ids,
        )
        # A near miss says why the document doesn't answer, which can quote it. The question stays.
        await run(
            conn,
            "UPDATE test_questions SET body = jsonb_set(body, '{near_miss}', 'null') WHERE domain_id = :dm "
            "AND body -> 'near_miss' ->> 'doc_id' = "
            "(SELECT external_id FROM documents WHERE document_id = :d)",
            dm=job.tenant.domain_id,
            d=document_id,
        )


async def _unused_files(job: Run, conn: AsyncConnection) -> list[str]:
    """Originals and parsed texts that no live version points at, including any left by a crash."""
    used = {
        r[0]
        for r in await run(
            conn,
            f"SELECT 'org/' || v.org_id || '/original/' || v.content_sha256 FROM document_versions v WHERE {ALIVE} "  # noqa: S608
            "UNION SELECT text_ref FROM parsed_versions UNION SELECT layout_ref FROM parsed_versions",
        )
    }
    stored = [
        k for kind in ("original", "parsed") for k in await _keys(job.services.store, job.tenant.org_id, kind)
    ]
    return [k for k in stored if k not in used]


async def purge_document(job: Run) -> None:
    document_id, tombstone_id = job.uuid("document_id"), job.uuid("tombstone_id")
    org, tenant = job.tenant.org_id, job.tenant
    async with job.session() as conn:
        tombstone = await one(
            conn,
            "SELECT version, purged_at FROM tombstones WHERE tombstone_id = :t AND document_id = :d",
            t=tombstone_id,
            d=document_id,
        )
    if tombstone is None or tombstone.purged_at is not None:
        return
    version: str | None = tombstone.version
    mine = "document_id = :d AND (CAST(:v AS text) IS NULL OR version = :v)"

    # Held across every step, so nothing can write this domain's passages or vectors meanwhile.
    async with job.session() as holder:
        await lock_domain(holder, org, tenant.domain_id)
        async with job.session() as conn:
            if version is None:
                # The API can't write these: row security refuses a person both. The ID the
                # document was uploaded as stays until the end: stored test sets name it by that.
                await run(
                    conn,
                    "UPDATE documents SET deleted_at = coalesce(deleted_at, now()), title = '' "
                    "WHERE document_id = :d",
                    d=document_id,
                )
            await run(
                conn, "UPDATE orgs SET tombstone_version = tombstone_version + 1 WHERE org_id = :o", o=org
            )
            collections = [
                r.collection
                for r in await run(
                    conn, "SELECT DISTINCT collection FROM indexes WHERE domain_id = :dm", dm=tenant.domain_id
                )
            ]

        await job.progress(0, len(STEPS), "index")
        vectors = job.services.vectors
        found = [
            await vectors.count(tenant, c, document_id=document_id, version=version) for c in collections
        ]
        await _record(job, tombstone_id, "vectors", sum(found))
        for collection in collections:
            await vectors.delete_document(tenant, collection, document_id, version)

        await job.progress(1, len(STEPS), "passages")
        async with job.session() as conn:
            count = (
                await one(conn, f"SELECT count(*) AS n FROM chunks WHERE {mine}", d=document_id, v=version)  # noqa: S608
            ).n
        await _record(job, tombstone_id, "passages", count)
        async with job.session() as conn:
            await run(conn, f"DELETE FROM chunks WHERE {mine}", d=document_id, v=version)  # noqa: S608
            await run(conn, f"DELETE FROM parsed_versions WHERE {mine}", d=document_id, v=version)  # noqa: S608

        await job.progress(2, len(STEPS), "embeddings")
        unused = (
            "FROM embeddings e WHERE e.domain_id = :dm AND NOT EXISTS (SELECT 1 FROM chunks c "
            "WHERE c.org_id = e.org_id AND c.domain_id = e.domain_id AND c.content_sha256 = e.input_sha256)"
        )
        async with job.session() as conn:
            count = (await one(conn, f"SELECT count(*) AS n {unused}", dm=tenant.domain_id)).n
        await _record(job, tombstone_id, "stored_embeddings", count)
        async with job.session() as conn:
            await run(conn, f"DELETE {unused}", dm=tenant.domain_id)

        await job.progress(3, len(STEPS), "files")
        async with job.session() as conn:
            await lock_files(conn, org)
            gone = await _unused_files(job, conn)
            await _record(job, tombstone_id, "files", len(gone))
            for key in gone:
                await job.files.delete(key)

        await job.progress(4, len(STEPS), "traces")
        await _scrub_traces(job, tombstone_id, document_id, version)

        # After the traces: the questions say which traces and copies hold their words.
        await job.progress(5, len(STEPS), "tests")
        await _remove_tests(job, tombstone_id, document_id)

        await job.progress(6, len(STEPS), "check")
        await _check(job, document_id, version, collections, unused)
        async with job.session() as conn:
            if version is None:
                await run(
                    conn,
                    "UPDATE documents SET external_id = 'deleted-' || document_id, "
                    "family = 'deleted-' || document_id WHERE document_id = :d",
                    d=document_id,
                )
            # Every number is present, so that a step with nothing to remove reports zero.
            await run(
                conn,
                "UPDATE tombstones SET purged_at = now(), removed = jsonb_build_object('files', 0, 'passages', 0, "
                "'vectors', 0, 'stored_embeddings', 0, 'traces_scrubbed', 0, 'test_questions', 0, "
                "'test_set_copies', 0) || coalesce(removed, '{}') "
                "WHERE tombstone_id = :t",
                t=tombstone_id,
            )


def of_document(passage: dict[str, Any], document_id: UUID, version: str | None) -> bool:
    return passage["document_id"] == str(document_id) and (version is None or passage["version"] == version)


# What a sentence such as "the strongest passage came from <title>" says once the title is gone.
DELETED_TITLE = "a deleted document"


def forget(
    record: dict[str, Any],
    document_id: UUID,
    version: str | None,
    at: str,
    kept: frozenset[str] = frozenset(),
    *,
    asked: bool = False,
) -> bool:
    """Take the document's text out of a record, whether or not it reached the prompt.
    `asked` says the question itself quotes the document. True if anything changed."""
    used = asked or in_prompt(record, document_id, version)
    hit = used and bool(references(record))
    mine = [
        p
        for p in record.get("passages", [])
        if of_document(p, document_id, version) and (p.get("text_ref") or p.get("matched_words"))
    ]
    for passage in mine:
        passage["text_ref"], passage["matched_words"] = "", []
    # Only a title another document still has is kept: the deleted one may have had other titles
    # before, which nothing remembers. Looked at even when the texts are gone already, because
    # the purge of another document the answer used takes those and leaves this one's title.
    named = [
        why["values"]
        for why in record.get("why", [])
        if used and why.get("values", {}).get("title", DELETED_TITLE) not in kept | {DELETED_TITLE}
    ]
    for values in named:
        values["title"] = DELETED_TITLE
    if hit:
        scrub(record, at)
    elif mine or named:
        record.setdefault("amended", []).append(
            {"at": at, "reason": "document_deleted", "removed": "text_purged"}
        )
    return bool(hit or mine or named)


async def _titles(conn: AsyncConnection, document_id: UUID, version: str | None) -> dict[UUID, str]:
    """The titles that stay. A deleted version leaves its document, and so its title, in place."""
    rows = await run(conn, "SELECT document_id, title FROM documents WHERE title <> ''")
    return {r.document_id: r.title for r in rows if version is not None or r.document_id != document_id}


def _kept(record: dict[str, Any], titles: dict[UUID, str]) -> frozenset[str]:
    used = {UUID(p["document_id"]) for p in record.get("passages", []) if p["document_id"]}
    return frozenset(titles[d] for d in used if d in titles)


async def _scrub_traces(job: Run, tombstone_id: UUID, document_id: UUID, version: str | None) -> None:
    async with job.session() as conn:
        await lock_traces(conn, job.tenant.org_id)
    async with job.session() as conn:
        traces = await _traces(conn, document_id)
        # A test question that quotes the document puts its words in every trace that asked it,
        # whether or not the document was found for the answer.
        ids = await _questions(conn, job.tenant.domain_id, document_id)
        asked = await run(
            conn,
            "SELECT trace_id, record FROM traces WHERE domain_id = :dm AND run_id IS NOT NULL "
            "AND question_id = ANY(:ids)",
            dm=job.tenant.domain_id,
            ids=ids,
        )
        quoting = {t.trace_id for t in asked}
        traces = list({t.trace_id: t for t in [*traces, *asked]}.values())
        hit = [
            t
            for t in traces
            if (t.trace_id in quoting or in_prompt(t.record, document_id, version)) and references(t.record)
        ]
        refs = set().union(*(references(t.record) for t in hit)) if hit else set()
        refs |= {
            p["text_ref"]
            for t in traces
            for p in t.record.get("passages", [])
            if of_document(p, document_id, version) and p.get("text_ref")
        }
        # A text another answer also holds, such as the same question asked again without this
        # document, or the same passage in another document, is theirs to keep.
        shared = await run(
            conn,
            "SELECT DISTINCT x FROM traces t, LATERAL (VALUES (t.record ->> 'question_ref'), "
            "(t.record -> 'prompt' ->> 'text_ref'), (t.record -> 'answer' ->> 'text_ref')) AS r(x) "
            "WHERE t.trace_id <> ALL(:ids) AND x = ANY(:refs) "
            "UNION SELECT p ->> 'text_ref' FROM traces t, jsonb_array_elements(t.record -> 'passages') p "
            "WHERE p ->> 'text_ref' = ANY(:refs) AND NOT (p ->> 'document_id' = :d "
            "AND (CAST(:v AS text) IS NULL OR p ->> 'version' = :v))",
            ids=[t.trace_id for t in hit],
            refs=sorted(refs),
            d=str(document_id),
            v=version,
        )
    await _record(job, tombstone_id, "traces_scrubbed", len(hit))
    # Files first: if this stops half way, the records still say which files to remove.
    gone = {
        f"org/{job.tenant.org_id}/{kind}/{ref}"
        for ref in refs - {r.x for r in shared}
        for kind in ("prompt", "artifact")
    }
    for key in sorted(gone):
        await job.files.delete(key)
    # Look again while the records still name them. A store that can't answer raises, and one
    # that kept a file fails the job: neither counts as deleted.
    for kind in ("prompt", "artifact"):
        if gone.intersection(await _keys(job.services.store, job.tenant.org_id, kind)):
            raise JobFailed("left_trace_files")
    at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = sorted(t.trace_id for t in hit)
    async with job.session() as conn:
        titles = await _titles(conn, document_id, version)
        # Read again and held: another purge may have cleaned the same records since.
        fresh = await run(
            conn,
            "SELECT trace_id, record FROM traces WHERE trace_id = ANY(:ids) ORDER BY trace_id FOR UPDATE",
            ids=[t.trace_id for t in traces],
        )
        for trace in fresh:
            kept = _kept(trace.record, titles)
            if forget(trace.record, document_id, version, at, kept, asked=trace.trace_id in quoting):
                await run(
                    conn,
                    "UPDATE traces SET record = CAST(:r AS jsonb) WHERE trace_id = :t",
                    r=json.dumps(trace.record),
                    t=trace.trace_id,
                )
        # Verdicts, labels and diagnoses quote the passages, so they go with the text.
        for table in ("judge_verdicts", "human_labels", "diagnoses"):
            await run(conn, f"DELETE FROM {table} WHERE trace_id = ANY(:ids)", ids=ids)  # noqa: S608


async def _check(
    job: Run, document_id: UUID, version: str | None, collections: list[str], unused: str
) -> None:
    """Look in every place again. Anything left fails the job and names the place."""
    mine = "document_id = :d AND (CAST(:v AS text) IS NULL OR version = :v)"
    left: dict[str, int] = {}
    for collection in collections:
        found = await job.services.vectors.count(
            job.tenant, collection, document_id=document_id, version=version
        )
        left["vectors"] = left.get("vectors", 0) + found
    async with job.session() as conn:
        for name, table in (("passages", "chunks"), ("parsed_text", "parsed_versions")):
            left[name] = (
                await one(conn, f"SELECT count(*) AS n FROM {table} WHERE {mine}", d=document_id, v=version)  # noqa: S608
            ).n
        left["embeddings"] = (await one(conn, f"SELECT count(*) AS n {unused}", dm=job.tenant.domain_id)).n
        await lock_files(conn, job.tenant.org_id)
        left["files"] = len(await _unused_files(job, conn))
        titles = await _titles(conn, document_id, version)
        left["traces"] = sum(
            forget(t.record, document_id, version, "", _kept(t.record, titles))
            for t in await _traces(conn, document_id)
        )
        left["test_questions"] = len(await _questions(conn, job.tenant.domain_id, document_id))
        left["test_set_copies"] = len(await _copies(job, conn, set(), document_id))
    for name, count in left.items():
        if count:
            raise JobFailed(f"left_{name}")
