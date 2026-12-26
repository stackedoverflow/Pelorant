"""The worker: claims parse, index and purge jobs, one at a time, and keeps each lease alive."""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from assay_platform.core.db import Database
from assay_platform.core.jobs import Job, JobWorker
from assay_platform.core.settings import Settings
from assay_platform.files.store import ObjectStore, OrgFiles
from assay_platform.store.vectors import Tenant, Vectors

from .db import one
from .models import ModelFailed, ModelLayer

log = logging.getLogger("assay.worker")
BEAT_SECONDS = 10
POLL_SECONDS = 1.0


class Queue(Protocol):
    async def claim(self, kinds: list[str]) -> Job | None: ...
    async def heartbeat(self, job: Job, *, done: int, total: int, stage: str) -> bool: ...
    async def complete(self, job: Job) -> bool: ...
    async def fail(self, job: Job, error: str) -> bool: ...
    def session(self, job: Job) -> AbstractAsyncContextManager[AsyncConnection]:
        """A system transaction inside the job's organisation. Only the queue may open one."""
        ...


class JobFailed(Exception):
    """`code` is a short code, never a message that could quote a document."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class Services:
    queue: Queue
    store: ObjectStore
    vectors: Vectors
    models: ModelLayer


@dataclass
class Run:
    """One claimed job and what it may use."""

    services: Services
    job: Job
    tenant: Tenant
    files: OrgFiles
    state: tuple[int, int, str] = field(default=(0, 0, "start"))

    def session(self) -> AbstractAsyncContextManager[AsyncConnection]:
        return self.services.queue.session(self.job)

    def uuid(self, name: str) -> UUID:
        return UUID(self.job.payload[name])

    async def progress(self, done: int, total: int, stage: str) -> None:
        self.state = (done, total, stage)
        await self.beat()

    async def beat(self) -> None:
        done, total, stage = self.state
        if not await self.services.queue.heartbeat(self.job, done=done, total=total, stage=stage):
            raise JobFailed("lease_lost")


Handler = Callable[[Run], Awaitable[None]]


def _handlers() -> dict[str, Handler]:
    from assay_platform.releases.build import build_index
    from assay_platform.runs.job import handle as run_eval

    from .parsing import parse_document
    from .purge import purge_document

    return {
        "document.parse": parse_document,
        "index.build": build_index,
        "document.purge": purge_document,
        "eval.run": run_eval,
    }


async def _keep_alive(run: Run, work: asyncio.Task[None]) -> None:
    while True:
        await asyncio.sleep(BEAT_SECONDS)
        try:
            await run.beat()
        except JobFailed:
            # Another worker holds the job now: stop before writing anything more.
            work.cancel()
            return
        except Exception as error:
            log.warning("heartbeat failed: %s", type(error).__name__)


async def run_one(services: Services) -> bool:
    """Claim and do one job. False when none is waiting."""
    handlers = _handlers()
    job = await services.queue.claim(list(handlers))
    if job is None:
        return False
    try:
        if job.org_id is None:
            raise JobFailed("no_organisation")
        async with services.queue.session(job) as conn:
            files = await services.store.for_org(conn, job.org_id)
        run = Run(services, job, Tenant(job.org_id, UUID(job.payload["domain_id"])), files)
        work: asyncio.Task[None] = asyncio.ensure_future(handlers[job.kind](run))
        beating = asyncio.create_task(_keep_alive(run, work))
        try:
            await work
        finally:
            beating.cancel()
            work.cancel()
    except (JobFailed, ModelFailed) as error:
        await _failed(services, job, error.code)
    except asyncio.CancelledError:
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            raise  # the worker is stopping; the lease will run out and the job is claimed again
        log.warning("job %s: lease lost", job.job_id)
    except Exception as error:
        await _failed(services, job, "internal", type(error).__name__)
    else:
        await services.queue.complete(job)
        log.info("job %s %s done", job.job_id, job.kind)
    return True


async def _failed(services: Services, job: Job, code: str, kind: str = "") -> None:
    log.warning("job %s %s failed: %s %s", job.job_id, job.kind, code, kind)
    final = job.attempts >= job.max_attempts
    if await services.queue.fail(job, code) and final and job.kind == "index.build":
        async with services.queue.session(job) as conn:
            await one(
                conn,
                "UPDATE indexes SET state = 'failed' WHERE domain_id = :d AND index_id = :i AND state = 'building' "
                "RETURNING 1",
                d=UUID(job.payload["domain_id"]),
                i=job.payload["index_id"],
            )


async def work(services: Services, *, once: bool = False) -> None:
    while True:
        try:
            busy = await run_one(services)
        except Exception as error:
            log.error("the queue can't be read: %s", type(error).__name__)
            busy = False
        if not busy:
            if once:
                return
            await asyncio.sleep(POLL_SECONDS)


def main(queue: Callable[[Database], Queue] | None = None) -> int:
    """`assay-platform work`."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings.from_env()
    if queue is None and not hasattr(JobWorker, "session"):
        log.error(
            "this build can't run jobs yet: core/jobs.py needs JobWorker.session. Add it, then start the worker again"
        )
        return 1

    async def start() -> None:
        db = Database(settings.app_url())
        vectors = Vectors.from_env(settings.secret("qdrant_key"))
        store = ObjectStore(settings)
        # With the method missing this is refused above, so the cast is only for the type checker.
        made: Queue = (queue or JobWorker)(db)  # type: ignore[assignment,arg-type,unused-ignore]
        try:
            await store.ensure_bucket()
            await work(Services(made, store, vectors, ModelLayer.from_env(settings)))
        finally:
            await vectors.close()
            await db.close()

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(start())
    return 0
