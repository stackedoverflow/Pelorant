"""Copies of a trace the gateway wrote, with chosen values, for tests that need many or odd ones."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

from tests.support import World


async def record_of(world: World, trace_id: str | UUID) -> dict[str, Any]:
    found: Any = await world.scalar("SELECT record::jsonb FROM traces WHERE trace_id = :t", t=trace_id)
    return dict(json.loads(found) if isinstance(found, str) else found)


async def copy(
    world: World,
    seed: str,
    change: Callable[[dict[str, Any]], None] | None = None,
    *,
    at: datetime | None = None,
    **fields: object,
) -> str:
    """Store the seed again under a new ID. `fields` replace record fields; the columns follow."""
    record = await record_of(world, seed)
    record |= {"trace_id": str(uuid7()), **fields}
    started = at or datetime.now(UTC)
    record["started_at"] = started.isoformat().replace("+00:00", "Z")
    if change:
        change(record)
    await world.sql(
        "INSERT INTO traces (org_id, trace_id, domain_id, session_id, user_id, run_id, question_id, kind, traffic, "
        "role, release_id, started_at, outcome, complete, degraded, total_us, first_token_us, cost_nano, "
        "slowest_stage, documents, record) SELECT org_id, :t, domain_id, session_id, user_id, :run, :question, :kind, "
        "traffic, role, :release, :at, :outcome, :complete, :degraded, :total, first_token_us, :cost, slowest_stage, "
        "documents, CAST(:record AS jsonb) FROM traces WHERE trace_id = :seed",
        t=UUID(record["trace_id"]),
        run=None if record["run_id"] is None else UUID(record["run_id"]),
        question=record["question_id"],
        kind=record["kind"],
        release=record["used"]["release_id"],
        at=started,
        outcome=record["outcome"],
        complete=record["complete"],
        degraded=bool(record["degraded"]),
        total=record["total_us"],
        cost=record["cost_nano"],
        record=json.dumps(record),
        seed=UUID(seed),
    )
    trace_id: str = record["trace_id"]
    return trace_id
