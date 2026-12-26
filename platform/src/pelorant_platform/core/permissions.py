"""contracts/permissions.json, and the one function that reads it."""

import json
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from pathlib import Path
from uuid import UUID

from .settings import Settings

_VALUES = {"no", "yes", "own_domains", "readable", "grant", "aggregate", "grant_or_aggregate"}
RoleAssignment = tuple[str, UUID | None]


class Level(StrEnum):
    """What a person may do, from nothing to everything."""

    NO = "no"
    NEEDS_GRANT = "needs_grant"
    AGGREGATE = "aggregate"  # numbers only
    READABLE = "readable"  # limited by document access groups
    FULL = "full"


_ORDER = list(Level)


@dataclass(frozen=True)
class Matrix:
    roles: tuple[str, ...]
    actions: dict[str, dict[str, str]]


@cache
def load_matrix(path: Path) -> Matrix:
    data = json.loads(path.read_text(encoding="utf-8"))
    roles = tuple(data["roles"])
    for action, row in data["actions"].items():
        if set(row) != set(roles) or set(row.values()) - _VALUES:
            raise ValueError(f"permissions.json: the row for {action} is incomplete or has an unknown value")
    return Matrix(roles, data["actions"])


def matrix() -> Matrix:
    return load_matrix(Settings.from_env().contracts_dir / "permissions.json")


@dataclass(frozen=True)
class Subject:
    """A person as the database sees them now, never as a token describes them."""

    platform_admin: bool
    roles: frozenset[RoleAssignment]  # in the organisation being acted in
    has_grant: bool = False


def authorize(subject: Subject, action: str, domain_id: UUID | None = None) -> Level:
    """Every action goes through here. An unknown action is a programming error."""
    row = matrix().actions[action]
    if subject.platform_admin:
        value = row["platform_admin"]
        if value == "grant":
            return Level.FULL if subject.has_grant else Level.NEEDS_GRANT
        if value == "grant_or_aggregate":
            return Level.FULL if subject.has_grant else Level.AGGREGATE
        return {"yes": Level.FULL, "aggregate": Level.AGGREGATE}.get(value, Level.NO)
    best = Level.NO
    for role, role_domain in subject.roles:
        value = row[role]
        assigned = domain_id is not None and role_domain == domain_id
        if value == "yes" or (value == "own_domains" and assigned):
            level = Level.FULL
        elif value == "readable" and assigned:
            level = Level.READABLE
        else:
            continue
        best = max(best, level, key=_ORDER.index)
    return best
