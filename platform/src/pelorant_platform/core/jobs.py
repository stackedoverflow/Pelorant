"""The job queue: claim with SKIP LOCKED, lease and heartbeat, retry with backoff.

`attempts` doubles as the fencing token. A worker whose lease expired and whose
job was claimed again holds an old number, so its writes change nothing.
"""

import json
import re
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncConnection

from .db import Database
from .scope import SystemScope

LEASE = timedelta(seconds=60)
BACKOFF_BASE = timedelta(seconds=5)
BACKOFF_MAX = timedelta(hours=1)
_HEX_ID = re.compile(r"[0-9a-f]{32}|[0-9a-f]{64}")
_CODE = re.compile(r"[a-z0-9_.]{1,80}")

Payload = dict[str, UUID | str | list[UUID] | list[str]]


@dataclass(frozen=True)
class Job:
    job_id: UUID
    org_id: UUID | None
    kind: str
    payload: dict[str, Any]
    state: str
    progress: dict[str, Any]
    attempts: int
    max_attempts: int
    error: str | None
    run_after: datetime
    leased_until: datetime | None


_COLUMNS = (
    "job_id, org_id, kind, payload, state, progress, attempts, max_attempts, error, run_after, leased_until"
)


def _job(row: Row[Any]) -> Job:
    return Job(**row._mapping)


def _ids(value: object) -> str | list[str]:
    """Payloads hold IDs only: the worker loads anything else under its own scope."""
    if isinstance(value, list):
        return [one for item in value if isinstance(one := _ids(item), str)] if value else []
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, str) and _HEX_ID.fullmatch(value):
        return value
    raise ValueError("a job payload holds IDs only")


async def enqueue(
    conn: AsyncConnection,
    *,
    org_id: UUID | None,
    kind: str,
    payload: Payload,
    dedupe_key: str | None = None,
    max_attempts: int = 3,
) -> UUID:
    """Add a job inside the caller's transaction. With a dedupe key, return the job already there.

    Only organisation admins, domain owners and workers may; a job with no organisation is for workers.

    A failed or cancelled job with that key is queued again; a finished one stays finished.
    """
    body = json.dumps({name: _ids(value) for name, value in payload.items()})
    job_id = uuid7()
    added = await conn.execute(
        text(
            "INSERT INTO jobs (job_id, org_id, kind, payload, dedupe_key, max_attempts) "
            "VALUES (:id, :org, :kind, CAST(:payload AS jsonb), :key, :max) "
            "ON CONFLICT (org_id, dedupe_key) WHERE dedupe_key IS NOT NULL DO NOTHING"
        ),
        {"id": job_id, "org": org_id, "kind": kind, "payload": body, "key": dedupe_key, "max": max_attempts},
    )
    if added.rowcount == 1:
        return job_id
    existing: UUID = (
        await conn.execute(
            text(
                "SELECT job_id FROM jobs WHERE org_id IS NOT DISTINCT FROM CAST(:org AS uuid) "
                "AND dedupe_key = :key"
            ),
            {"org": org_id, "key": dedupe_key},
        )
    ).scalar_one()
    await conn.execute(
        text(
            "UPDATE jobs SET state = 'queued', attempts = 0, error = NULL, finished_at = NULL, run_after = now() "
            "WHERE job_id = :id AND state IN ('failed', 'cancelled')"
        ),
        {"id": existing},
    )
    return existing


async def get(conn: AsyncConnection, job_id: UUID) -> Job | None:
    """For the interface: state and progress, under the caller's own scope."""
    row = (
        await conn.execute(text(f"SELECT {_COLUMNS} FROM jobs WHERE job_id = :id"), {"id": job_id})  # noqa: S608
    ).first()
    return _job(row) if row else None


class JobWorker:
    """The worker's side of the queue. Each call is its own short transaction."""

    def __init__(self, db: Database, *, lease: timedelta = LEASE, backoff: timedelta = BACKOFF_BASE) -> None:
        self._db = db
        self._lease = lease
        self._backoff = backoff
        self._scope = SystemScope(org_id=None)

    def session(self, job: Job) -> AbstractAsyncContextManager[AsyncConnection]:
        """A transaction limited to the job's organisation. A job without one gets none."""
        if job.org_id is None:
            raise ValueError("this job belongs to no organisation")
        return self._db.system_session(SystemScope(job.org_id))

    async def claim(self, kinds: list[str]) -> Job | None:
        async with self._db.system_session(self._scope) as conn:
            # A worker that died on its last attempt leaves a job nobody would claim again.
            await conn.execute(
                text(
                    "UPDATE jobs SET state = 'failed', error = 'lease_expired', leased_until = NULL, "
                    "finished_at = clock_timestamp() WHERE job_id IN (SELECT job_id FROM jobs "
                    "WHERE state = 'running' AND leased_until < clock_timestamp() AND attempts >= max_attempts "
                    "FOR UPDATE SKIP LOCKED)"
                )
            )
            row = (
                await conn.execute(
                    text(
                        "UPDATE jobs SET state = 'running', attempts = attempts + 1, "  # noqa: S608
                        "leased_until = clock_timestamp() + :lease WHERE job_id = ("
                        "  SELECT job_id FROM jobs WHERE kind = ANY(:kinds) AND ("
                        "    (state = 'queued' AND run_after <= clock_timestamp()) OR "
                        "    (state = 'running' AND leased_until < clock_timestamp() AND attempts < max_attempts)) "
                        f"  ORDER BY run_after, job_id FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING {_COLUMNS}"
                    ),
                    {"lease": self._lease, "kinds": kinds},
                )
            ).first()
        return _job(row) if row else None

    async def _update(self, job: Job, assignments: str, values: dict[str, object]) -> bool:
        async with self._db.system_session(self._scope) as conn:
            result = await conn.execute(
                text(
                    f"UPDATE jobs SET {assignments} "  # noqa: S608 (fixed fragments from this class)
                    "WHERE job_id = :id AND state = 'running' AND attempts = :attempt"
                ),
                {**values, "id": job.job_id, "attempt": job.attempts},
            )
        return result.rowcount == 1

    async def heartbeat(self, job: Job, *, done: int, total: int, stage: str) -> bool:
        """Extend the lease and report progress. False means the job is no longer ours: stop."""
        if not _CODE.fullmatch(stage):
            raise ValueError("stage is a short code")
        return await self._update(
            job,
            "leased_until = clock_timestamp() + :lease, progress = CAST(:progress AS jsonb)",
            {"lease": self._lease, "progress": json.dumps({"done": done, "total": total, "stage": stage})},
        )

    async def complete(self, job: Job) -> bool:
        return await self._update(
            job, "state = 'done', leased_until = NULL, error = NULL, finished_at = clock_timestamp()", {}
        )

    async def fail(self, job: Job, error: str) -> bool:
        """`error` is a code, not an exception message, which could quote content."""
        if not _CODE.fullmatch(error):
            raise ValueError("error is a short code")
        if job.attempts >= job.max_attempts:
            return await self._update(
                job,
                "state = 'failed', leased_until = NULL, error = :error, finished_at = clock_timestamp()",
                {"error": error},
            )
        delay = min(self._backoff * 2 ** (job.attempts - 1), BACKOFF_MAX)
        return await self._update(
            job,
            "state = 'queued', leased_until = NULL, error = :error, run_after = clock_timestamp() + :delay",
            {"error": error, "delay": delay},
        )
