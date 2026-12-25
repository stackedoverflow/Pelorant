"""The audit log. Call it inside the transaction that does the thing, so both happen or neither."""

import json
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

Detail = dict[str, str | int | bool | None]


async def record(
    conn: AsyncConnection,
    *,
    org_id: UUID | None,
    actor_id: UUID | None,
    action: str,
    object_kind: str,
    object_id: str,
    detail: Detail | None = None,
    grant_id: UUID | None = None,
) -> None:
    """`detail` holds IDs, enum values and counts, never names, emails, titles or content."""
    # No RETURNING: rows with no organisation can be written but not read back by the service role.
    await conn.execute(
        text(
            "INSERT INTO audit_log (org_id, entry_id, actor_id, action, object_kind, object_id, detail, grant_id) "
            "VALUES (:org, :entry, :actor, :action, :kind, :object, CAST(:detail AS jsonb), :grant)"
        ),
        {
            "org": org_id,
            "entry": uuid7(),
            "actor": actor_id,
            "action": action,
            "kind": object_kind,
            "object": object_id,
            "detail": json.dumps(detail or {}),
            "grant": grant_id,
        },
    )
