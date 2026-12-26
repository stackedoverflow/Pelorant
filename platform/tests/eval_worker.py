"""Runs eval jobs the way the platform's worker will: claim, keep the lease, complete or fail.

As a program it can be told to kill itself (SIGKILL) at the most expensive moment there is:
after the gateway has answered and before the result is saved.
"""

import asyncio
import contextlib
import os
import signal
import sys
from datetime import timedelta
from typing import Any

from pelorant_platform.core.db import Database
from pelorant_platform.core.jobs import Job, JobWorker
from pelorant_platform.core.settings import Settings
from pelorant_platform.runs import job as eval_job


class Claimed:
    def __init__(self, queue: JobWorker, job: Job) -> None:
        self.queue, self.job = queue, job
        self.state = (0, 0, "start")

    async def progress(self, done: int, total: int, stage: str) -> None:
        self.state = (done, total, stage)
        await self.beat()

    async def beat(self) -> None:
        done, total, stage = self.state
        if not await self.queue.heartbeat(self.job, done=done, total=total, stage=stage):
            raise RuntimeError("the lease was lost")


async def work_one(
    db: Database,
    settings: Settings,
    gateway_url: str,
    *,
    lease: float = 30,
    settle: float = 0.5,
    pauses: tuple[float, float, float] = (0.05, 0.05, 0.05),
) -> Job | None:
    """Claim one eval job and carry it out. None when there is nothing to claim."""
    queue = JobWorker(db, lease=timedelta(seconds=lease), backoff=timedelta(0))
    job = await queue.claim(["eval.run"])
    if job is None:
        return None
    claimed = Claimed(queue, job)

    async def keep_alive() -> None:
        while True:
            await asyncio.sleep(lease / 3)
            await claimed.beat()

    beating = asyncio.create_task(keep_alive())
    try:
        await eval_job.carry_out(db, settings, claimed, gateway_url=gateway_url, settle=settle, pauses=pauses)
    except Exception:
        await queue.fail(job, "internal")
        raise
    else:
        await queue.complete(job)
    finally:
        beating.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await beating
    return job


async def main(gateway_url: str, die_at: int, lease: float, settle: float, pause: float = 0.05) -> None:
    if die_at:
        save = eval_job._Store.save
        saved = 0

        async def save_or_die(self: Any, result: Any) -> None:
            nonlocal saved
            saved += 1
            if saved == die_at:
                os.kill(os.getpid(), signal.SIGKILL)
            await save(self, result)

        eval_job._Store.save = save_or_die  # type: ignore[method-assign]
    settings = Settings.from_env()
    db = Database(settings.app_url())
    try:
        # The queue is the database, so there is no event to wait for.
        pauses = (pause, pause, pause)
        while await work_one(db, settings, gateway_url, lease=lease, settle=settle, pauses=pauses) is None:  # noqa: ASYNC110
            await asyncio.sleep(0.2)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], int(sys.argv[2]), *map(float, sys.argv[3:])))
