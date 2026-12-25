"""Settings that inherit platform, then organisation, then domain (SPEC 2).

An organisation of None means the platform defaults themselves.

Every resolved value says where it came from and what it overrides. The built-in
defaults are starting points, not tuned or measured values.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import audit
from .errors import Invalid, NotFound

Value = int | str | bool | None
Level = Literal["platform", "organisation", "domain"]


@dataclass(frozen=True)
class Key:
    default: Value
    low: int = 0
    high: int = 0
    choices: tuple[str, ...] = ()

    def check(self, value: object) -> Value:
        if self.choices:
            if isinstance(value, str) and value in self.choices:
                return value
            raise Invalid(f"Choose one of: {', '.join(self.choices)}.")
        # bool is an int in Python; it isn't one here.
        if type(value) is int and self.low <= value <= self.high:
            return value
        raise Invalid(f"Enter a whole number from {self.low} to {self.high}.")


KEYS: dict[str, Key] = {
    "retrieval.fusion_k": Key(60, 1, 1000),
    "retrieval.dense_weight_bp": Key(10_000, 0, 10_000),
    "retrieval.keyword_weight_bp": Key(10_000, 0, 10_000),
    "retrieval.rerank_passages_in": Key(40, 1, 200),
    "retrieval.rerank_passages_out": Key(8, 1, 100),
    "retrieval.context_token_budget": Key(4_000, 100, 100_000),
    # No default: a refusal threshold means nothing until a domain's evals choose it.
    "answer.refusal_threshold_micro": Key(None, -100_000_000, 100_000_000),
    "answer.degraded_policy": Key("refuse", choices=("answer", "refuse")),
}


@dataclass(frozen=True)
class Layer:
    level: Level
    value: Value
    stored: bool  # False for a built-in default
    set_by: UUID | None = None
    set_at: datetime | None = None


@dataclass(frozen=True)
class Resolved:
    key: str
    value: Value
    origin: Level | None  # None: not set anywhere
    overrides: list[Layer]  # what the winning value hides, nearest first


async def resolve(
    conn: AsyncConnection, org_id: UUID | None, domain_id: UUID | None = None
) -> list[Resolved]:
    rows = await conn.execute(
        text(
            "SELECT org_id, domain_id, key, value, set_by, set_at FROM config_values "
            "WHERE (org_id IS NULL OR org_id = :o) AND (domain_id IS NULL OR domain_id = CAST(:d AS uuid))"
        ),
        {"o": org_id, "d": domain_id},
    )
    stored: dict[tuple[str, Level], Layer] = {}
    for row in rows:
        level: Level = "platform" if row.org_id is None else "domain" if row.domain_id else "organisation"
        stored[row.key, level] = Layer(level, row.value, True, row.set_by, row.set_at)
    out = []
    for name, key in KEYS.items():
        layers: list[Layer] = []
        platform = stored.get((name, "platform"))
        if platform:
            layers.append(platform)
        elif key.default is not None:
            layers.append(Layer("platform", key.default, False))
        levels: tuple[Level, ...] = ("organisation", "domain")
        layers += [layer for level in levels if (layer := stored.get((name, level)))]
        winner = layers[-1] if layers else None
        out.append(
            Resolved(
                name,
                winner.value if winner else None,
                winner.level if winner else None,
                list(reversed(layers[:-1])),
            )
        )
    return out


async def set_value(
    conn: AsyncConnection,
    *,
    org_id: UUID | None,
    domain_id: UUID | None,
    key: str,
    value: object,
    actor_id: UUID,
) -> None:
    if key not in KEYS:
        raise NotFound
    checked = KEYS[key].check(value)
    await conn.execute(
        text(
            "INSERT INTO config_values (org_id, domain_id, key, value, set_by) "
            "VALUES (:o, :d, :k, CAST(:v AS jsonb), :by) ON CONFLICT (org_id, domain_id, key) "
            "DO UPDATE SET value = EXCLUDED.value, set_by = EXCLUDED.set_by, set_at = now()"
        ),
        {"o": org_id, "d": domain_id, "k": key, "v": json.dumps(checked), "by": actor_id},
    )
    await _audit(conn, org_id, domain_id, key, actor_id, "config.set", checked)


async def clear_value(
    conn: AsyncConnection, *, org_id: UUID | None, domain_id: UUID | None, key: str, actor_id: UUID
) -> None:
    """Remove an override, so the inherited value applies again."""
    result = await conn.execute(
        text(
            "DELETE FROM config_values WHERE org_id IS NOT DISTINCT FROM CAST(:o AS uuid) AND domain_id IS NOT DISTINCT FROM CAST(:d AS uuid) AND key = :k"
        ),
        {"o": org_id, "d": domain_id, "k": key},
    )
    if result.rowcount != 1:
        raise NotFound
    await _audit(conn, org_id, domain_id, key, actor_id, "config.clear", None)


async def _audit(
    conn: AsyncConnection,
    org_id: UUID | None,
    domain_id: UUID | None,
    key: str,
    actor_id: UUID,
    action: str,
    value: Value,
) -> None:
    await audit.record(
        conn,
        org_id=org_id,
        actor_id=actor_id,
        action=action,
        object_kind="config",
        object_id=key,
        detail={"domain_id": str(domain_id) if domain_id else None, "value": value},
    )
