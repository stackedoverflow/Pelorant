"""Small queries the jobs and the API share. Every one runs inside the caller's scoped transaction."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from .chunk import Chunk, chunk_id

# A database row, or a parsed JSON value: typed where it is checked, not at every access.
Record = Any
# A version is gone as soon as its tombstone is written, whole documents included.
ALIVE = (
    "NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.org_id = v.org_id AND t.document_id = v.document_id "
    "AND (t.version IS NULL OR t.version = v.version))"
)


async def run(conn: AsyncConnection, sql: str, /, **values: object) -> list[Record]:
    result = await conn.execute(text(sql), values)
    return list(result) if result.returns_rows else []


async def one(conn: AsyncConnection, sql: str, /, **values: object) -> Record:
    rows = await run(conn, sql, **values)
    return rows[0] if rows else None


async def lock_domain(conn: AsyncConnection, org_id: UUID, domain_id: UUID) -> None:
    """Held to the end of the transaction. Whoever writes a domain's passages, vectors or access
    takes it, so a purge or an access change can never be overtaken by an older write."""
    await run(conn, "SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=f"domain:{org_id}:{domain_id}")


async def lock_files(conn: AsyncConnection, org_id: UUID) -> None:
    """Held while a file is written and its row recorded, and while unused files are removed.
    Always taken after `lock_domain`, never before it."""
    await run(conn, "SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=f"files:{org_id}")


async def lock_traces(conn: AsyncConnection, org_id: UUID) -> None:
    """Waits for every record the gateway is storing now. It checks what may be kept, and stores
    it, holding this lock with others (`begin_record`). So once this is held and let go, a record
    is either there to be cleaned or was checked after the deletion."""
    await run(conn, "SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=f"traces:{org_id}")


async def store_chunks(
    conn: AsyncConnection,
    org_id: UUID,
    domain_id: UUID,
    document_id: UUID,
    version: str,
    parser: str,
    chunker: str,
    chunks: list[Chunk],
) -> None:
    if not chunks:
        return
    await conn.execute(
        text(
            "INSERT INTO chunks (org_id, chunk_id, domain_id, document_id, version, parser, chunker, ordinal, "
            "text, context, spans, page, boxes, tokens, content_sha256) VALUES (:o, :id, :dm, :d, :v, :p, :c, "
            ":n, :text, :context, CAST(:spans AS jsonb), :page, CAST(:boxes AS jsonb), :tokens, :sha) "
            "ON CONFLICT DO NOTHING"
        ),
        [
            {
                "o": org_id,
                "id": chunk_id(document_id, version, parser, chunker, c.ordinal),
                "dm": domain_id,
                "d": document_id,
                "v": version,
                "p": parser,
                "c": chunker,
                "n": c.ordinal,
                "text": c.text,
                "context": c.context,
                "spans": json.dumps([{"start": c.start, "end": c.end}]),
                "page": c.page,
                "boxes": json.dumps(c.boxes),
                "tokens": c.tokens,
                "sha": c.sha256,
            }
            for c in chunks
        ],
    )
