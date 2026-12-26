"""The index job: cut what needs cutting, embed what was never embedded, fill Qdrant, count."""

import json
import struct
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from pelorant_platform.ingest.chunk import chunk, chunker_id, sent_text, uncovered
from pelorant_platform.ingest.db import ALIVE, lock_domain, one, run, store_chunks
from pelorant_platform.ingest.work import JobFailed, Run
from pelorant_platform.store.vectors import Keyword, Point, collection_name

BATCH = 64

# The passages of this manifest's documents, leaving out anything deleted since.
_WANTED = (
    "FROM chunks c JOIN unnest(CAST(:docs AS uuid[]), CAST(:versions AS text[])) AS w(document_id, version) "
    "ON w.document_id = c.document_id AND w.version = c.version "
    "JOIN document_versions v ON v.org_id = c.org_id AND v.document_id = c.document_id AND v.version = c.version "
    f"WHERE c.domain_id = :dm AND c.parser = :parser AND c.chunker = :chunker AND {ALIVE}"
)


async def build_index(job: Run) -> None:
    index_id, tenant = job.job.payload["index_id"], job.tenant
    async with job.session() as conn:
        index = await one(
            conn,
            "SELECT state, collection FROM indexes WHERE domain_id = :dm AND index_id = :i",
            dm=tenant.domain_id,
            i=index_id,
        )
        if index is None or index.state == "ready":
            return
        release = await one(
            conn,
            "SELECT manifest FROM releases WHERE domain_id = :dm AND index_id = :i ORDER BY number LIMIT 1",
            dm=tenant.domain_id,
            i=index_id,
        )
        local_only = (
            await one(conn, "SELECT local_models_only FROM orgs WHERE org_id = :o", o=tenant.org_id)
        )[0]
    manifest: dict[str, Any] = release.manifest
    pinned = manifest["embedding"]
    embedder = (await job.services.models.connections()).get("embed")
    model_key = "{provider}/{model}/{revision}/{dimensions}".format(**pinned)
    if embedder is None or embedder.embedding_key != model_key:
        raise JobFailed("embedding_model_changed")
    if index.collection != collection_name(pinned["provider"], pinned["model"], pinned["dimensions"]):
        raise JobFailed("wrong_collection")

    parser = f"{manifest['parser']['name']}:{manifest['parser']['version']}"
    chunker = chunker_id(manifest["chunker"]["max_tokens"])
    scope: dict[str, object] = {
        "docs": [UUID(d["document_id"]) for d in manifest["documents"]],
        "versions": [d["version"] for d in manifest["documents"]],
        "dm": tenant.domain_id,
        "parser": parser,
        "chunker": chunker,
    }
    await _cut(job, manifest, parser, chunker)
    vectors = job.services.vectors
    await vectors.ensure_collection(tenant, index.collection, pinned["dimensions"])
    async with job.session() as conn:
        ids = [r[0] for r in await run(conn, f"SELECT c.chunk_id {_WANTED} ORDER BY c.chunk_id", **scope)]

    sparse = manifest["sparse"]
    keyword = Keyword(sparse["k1_milli"], sparse["b_milli"], sparse["language"])
    for start in range(0, len(ids), BATCH):
        await job.progress(start, len(ids), "embed")
        batch = ids[start : start + BATCH]
        # Looked up, paid for and saved under one lock, so two builds never pay for the same text,
        # and saved before anything else happens, so a killed job never pays again.
        async with job.session() as conn:
            await lock_domain(conn, tenant.org_id, tenant.domain_id)
            missing = await run(
                conn,
                f"SELECT DISTINCT ON (c.content_sha256) c.content_sha256, c.context, c.text, c.tokens {_WANTED} "  # noqa: S608
                "AND c.chunk_id = ANY(:ids) AND NOT EXISTS (SELECT 1 FROM embeddings e WHERE e.org_id = c.org_id "
                "AND e.domain_id = c.domain_id AND e.model = :model AND e.input_sha256 = c.content_sha256)",
                **scope,
                ids=batch,
                model=model_key,
            )
            if missing:
                made = await job.services.models.embed(
                    [sent_text(m.context, m.text) for m in missing],
                    expected=embedder,
                    org_id=tenant.org_id,
                    local_only=local_only,
                )
                await conn.execute(
                    text(
                        "INSERT INTO embeddings (org_id, domain_id, model, input_sha256, vector, tokens) "
                        "VALUES (:o, :dm, :model, :sha, :vector, :tokens) ON CONFLICT DO NOTHING"
                    ),
                    [
                        {
                            "o": tenant.org_id,
                            "dm": tenant.domain_id,
                            "model": model_key,
                            "sha": m.content_sha256,
                            "vector": struct.pack(f"<{len(v)}f", *v),
                            "tokens": m.tokens,
                        }
                        for m, v in zip(missing, made, strict=True)
                    ],
                )
        async with job.session() as conn:
            await lock_domain(conn, tenant.org_id, tenant.domain_id)
            points = await _points(conn, scope, batch, model_key)
            await vectors.upsert(tenant, index.collection, index_id, keyword, points)

    await job.progress(len(ids), len(ids), "verify")
    async with job.session() as conn:
        await lock_domain(conn, tenant.org_id, tenant.domain_id)
        expected = (await one(conn, f"SELECT count(*) AS n {_WANTED}", **scope)).n
        if await vectors.count(tenant, index.collection, index_id=index_id) != expected:
            raise JobFailed("count_mismatch")
        await run(
            conn,
            "UPDATE indexes SET state = 'ready', chunks = :n, built_at = now() WHERE domain_id = :dm AND index_id = :i",
            n=expected,
            dm=tenant.domain_id,
            i=index_id,
        )


async def _cut(job: Run, manifest: dict[str, Any], parser: str, chunker: str) -> None:
    """Passages for versions that have none under this chunker, from their stored parsed text."""
    documents = manifest["documents"]
    for n, d in enumerate(documents):
        if n % 20 == 0:
            await job.progress(n, len(documents), "chunk")
        document_id, version = UUID(d["document_id"]), d["version"]
        async with job.session() as conn:
            await lock_domain(conn, job.tenant.org_id, job.tenant.domain_id)
            found = await one(
                conn,
                "SELECT d.title, p.text_ref, p.layout_ref, p.words, EXISTS (SELECT 1 FROM chunks c WHERE "  # noqa: S608
                "c.document_id = v.document_id AND c.version = v.version AND c.parser = :p AND c.chunker = :c) AS cut "
                "FROM document_versions v JOIN documents d ON d.org_id = v.org_id AND d.document_id = v.document_id "
                "LEFT JOIN parsed_versions p ON p.org_id = v.org_id AND p.document_id = v.document_id "
                f"AND p.version = v.version AND p.parser = :p WHERE v.document_id = :d AND v.version = :v AND {ALIVE}",
                d=document_id,
                v=version,
                p=parser,
                c=chunker,
            )
            if found is None or found.cut:
                continue
            if found.text_ref is None:
                raise JobFailed("not_parsed")
            said = (await job.files.get(found.text_ref)).decode()
            blocks = json.loads(await job.files.get(found.layout_ref))["blocks"]
            chunks = chunk(said, blocks, found.title, manifest["chunker"]["max_tokens"])
            if uncovered(said, [(c.start, c.end) for c in chunks]):
                raise JobFailed("text_lost_in_chunks")
            await store_chunks(
                conn, job.tenant.org_id, job.tenant.domain_id, document_id, version, parser, chunker, chunks
            )


async def _points(
    conn: AsyncConnection, scope: dict[str, object], batch: list[str], model_key: str
) -> list[Point]:
    """Read again under the lock: access as it is now, and nothing deleted meanwhile."""
    rows = await run(
        conn,
        "SELECT x.*, d.access_groups, e.vector FROM (SELECT c.org_id, c.domain_id, c.chunk_id, c.document_id, "  # noqa: S608
        "c.version, c.context, c.text, c.content_sha256, v.effective_from, v.effective_to "
        f"{_WANTED} AND c.chunk_id = ANY(:ids)) x "
        "JOIN documents d ON d.org_id = x.org_id AND d.document_id = x.document_id "
        "JOIN embeddings e ON e.org_id = x.org_id AND e.domain_id = x.domain_id AND e.model = :model "
        "AND e.input_sha256 = x.content_sha256",
        **scope,
        ids=batch,
        model=model_key,
    )
    return [
        Point(
            r.chunk_id,
            r.document_id,
            r.version,
            r.access_groups,
            r.effective_from,
            r.effective_to,
            list(struct.unpack(f"<{len(r.vector) // 4}f", r.vector)),
            sent_text(r.context, r.text),
        )
        for r in rows
    ]
