"""Claiming, leases, retries, dedupe and recovery from a dead worker."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid7

import pytest
from pelorant_platform.core import jobs
from pelorant_platform.core.db import Database
from pelorant_platform.core.scope import SystemScope, _issue
from sqlalchemy import text

from tests.support import Tenant, World


def kind_name() -> str:
    return f"kind-{uuid7().hex}"


async def add(
    db: Database, tenant: Tenant, kind: str, dedupe_key: str | None = None, max_attempts: int = 3
) -> UUID:
    async with db.session(_issue(tenant.users["org_admin"].user_id, tenant.org_id)) as conn:
        return await jobs.enqueue(
            conn,
            org_id=tenant.org_id,
            kind=kind,
            payload={"domain_id": tenant.domain},
            dedupe_key=dedupe_key,
            max_attempts=max_attempts,
        )


async def look(db: Database, tenant: Tenant, job_id: UUID) -> jobs.Job:
    async with db.session(_issue(tenant.users["org_admin"].user_id, tenant.org_id)) as conn:
        job = await jobs.get(conn, job_id)
    assert job is not None
    return job


async def test_workers_claiming_at_once_never_share_a_job(db: Database, world: World) -> None:
    tenant, kind = await world.tenant(), kind_name()
    added = {await add(db, tenant, kind) for _ in range(6)}
    worker = jobs.JobWorker(db)
    claimed = await asyncio.gather(*[worker.claim([kind]) for _ in range(10)])
    got = [j.job_id for j in claimed if j]
    assert len(got) == len(set(got)) == 6
    assert set(got) == added


async def test_a_claim_skips_a_row_another_transaction_holds(db: Database, world: World) -> None:
    tenant, kind = await world.tenant(), kind_name()
    first, second = await add(db, tenant, kind), await add(db, tenant, kind)
    async with world.engine.begin() as holder:
        await holder.execute(text("SELECT 1 FROM jobs WHERE job_id = :j FOR UPDATE"), {"j": first})
        claimed = await asyncio.wait_for(jobs.JobWorker(db).claim([kind]), 5)
    assert claimed is not None
    assert claimed.job_id == second


async def test_heartbeat_reports_progress_and_complete_finishes(db: Database, world: World) -> None:
    tenant, kind = await world.tenant(), kind_name()
    job_id = await add(db, tenant, kind)
    worker = jobs.JobWorker(db)
    job = await worker.claim([kind])
    assert job is not None
    assert (job.org_id, job.attempts, job.payload) == (tenant.org_id, 1, {"domain_id": str(tenant.domain)})
    assert await worker.heartbeat(job, done=2, total=5, stage="embed")
    seen = await look(db, tenant, job_id)
    assert seen.progress == {"done": 2, "total": 5, "stage": "embed"}
    assert await worker.complete(job)
    assert (await look(db, tenant, job_id)).state == "done"
    assert not await worker.heartbeat(job, done=3, total=5, stage="embed")
    assert await worker.claim([kind]) is None


async def test_failures_retry_with_growing_delays_then_stop(db: Database, world: World) -> None:
    tenant, kind = await world.tenant(), kind_name()
    job_id = await add(db, tenant, kind)
    worker = jobs.JobWorker(db, backoff=timedelta(seconds=100))
    delays = []
    for attempt in (1, 2, 3):
        job = await worker.claim([kind])
        assert job is not None
        assert job.attempts == attempt
        assert await worker.fail(job, "parse_failed")
        state = await look(db, tenant, job_id)
        if attempt < 3:
            assert state.state == "queued"
            assert await worker.claim([kind]) is None  # not before run_after
            delays.append(
                await world.scalar(
                    "SELECT extract(epoch FROM run_after - clock_timestamp()) FROM jobs WHERE job_id = :j",
                    j=job_id,
                )
            )
            await world.sql("UPDATE jobs SET run_after = now() WHERE job_id = :j", j=job_id)
    assert 90 < delays[0] <= 100
    assert 190 < delays[1] <= 200
    state = await look(db, tenant, job_id)
    assert (state.state, state.error) == ("failed", "parse_failed")


async def test_a_dead_workers_job_is_taken_over_and_the_old_worker_is_fenced_out(
    db: Database, world: World
) -> None:
    tenant, kind = await world.tenant(), kind_name()
    job_id = await add(db, tenant, kind, max_attempts=2)
    dead = jobs.JobWorker(db, lease=timedelta(milliseconds=200))
    old = await dead.claim([kind])
    assert old is not None
    other = jobs.JobWorker(db, lease=timedelta(milliseconds=200))
    assert await other.claim([kind]) is None  # the lease is still live
    await asyncio.sleep(0.3)
    new = await other.claim([kind])
    assert new is not None
    assert new.job_id == job_id
    assert new.attempts == 2
    assert not await dead.complete(old)
    assert not await dead.fail(old, "late")
    # It dies again on its last attempt: the job must end, not stay "running" for ever.
    await asyncio.sleep(0.3)
    assert await other.claim([kind]) is None
    state = await look(db, tenant, job_id)
    assert (state.state, state.error) == ("failed", "lease_expired")


async def test_a_dedupe_key_adds_one_job_per_organisation(db: Database, world: World) -> None:
    first, second, kind = await world.tenant(), await world.tenant(), kind_name()
    key = f"index:{uuid7()}"
    a = await add(db, first, kind, key)
    assert await add(db, first, kind, key) == a
    assert await add(db, second, kind, key) != a  # another tenant's key neither blocks nor shows
    await world.sql("UPDATE jobs SET state = 'failed' WHERE job_id = :j", j=a)
    assert await add(db, first, kind, key) == a
    assert (await look(db, first, a)).state == "queued"
    await world.sql("UPDATE jobs SET state = 'done' WHERE job_id = :j", j=a)
    assert await add(db, first, kind, key) == a
    assert (await look(db, first, a)).state == "done"


async def test_platform_jobs_belong_to_workers(db: Database, world: World) -> None:
    kind, key = kind_name(), f"sweep:{uuid7()}"
    ids = []
    for _ in range(2):
        async with db.system_session(SystemScope(None)) as conn:
            ids.append(await jobs.enqueue(conn, org_id=None, kind=kind, payload={}, dedupe_key=key))
    assert ids[0] == ids[1]
    tenant = await world.tenant()
    async with db.session(_issue(tenant.users["org_admin"].user_id, tenant.org_id)) as conn:
        assert await jobs.get(conn, ids[0]) is None


async def test_a_job_is_not_added_if_its_transaction_fails(db: Database, world: World) -> None:
    tenant, kind = await world.tenant(), kind_name()

    async def upload_that_fails() -> None:
        async with db.session(_issue(tenant.users["org_admin"].user_id, tenant.org_id)) as conn:
            await jobs.enqueue(conn, org_id=tenant.org_id, kind=kind, payload={})
            raise RuntimeError("the upload failed")

    with pytest.raises(RuntimeError):
        await upload_that_fails()
    assert await jobs.JobWorker(db).claim([kind]) is None


@pytest.mark.parametrize("value", ["a document title", "someone@example.test", "", 7, {"a": 1}])
async def test_payloads_hold_ids_only(db: Database, world: World, value: object) -> None:
    tenant = await world.tenant()
    async with db.session(_issue(tenant.users["org_admin"].user_id, tenant.org_id)) as conn:
        with pytest.raises(ValueError, match="IDs only"):
            await jobs.enqueue(conn, org_id=tenant.org_id, kind="k", payload={"x": value})  # type: ignore[dict-item]
