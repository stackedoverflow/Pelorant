"""Who a database transaction acts for.

A `Scope` can only come out of a verification: a checked access token, password
or refresh token. Nothing a caller sends can build one (SPEC 1, rule 2).
"""

from dataclasses import dataclass
from uuid import UUID

_PROOF = object()


class Scope:
    """A verified person, inside one organisation (none for a platform admin's own space)."""

    __slots__ = ("org_id", "user_id")
    user_id: UUID
    org_id: UUID | None

    def __init__(self, user_id: UUID, org_id: UUID | None, *, proof: object) -> None:
        if proof is not _PROOF:
            raise TypeError("a Scope is issued by sign-in or token verification, not constructed")
        object.__setattr__(self, "user_id", user_id)
        object.__setattr__(self, "org_id", org_id)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("a Scope can't be changed")


def _issue(user_id: UUID, org_id: UUID | None) -> Scope:
    """Private: only the sign-in and request-context modules may call this (a test enforces it)."""
    return Scope(user_id, org_id, proof=_PROOF)


@dataclass(frozen=True)
class SystemScope:
    """For job workers and eval runs only, never while serving a person.

    `org_id` is None only for claiming jobs. `groups` is set only by eval runs
    that answer as a set of access groups.
    """

    org_id: UUID | None
    groups: tuple[UUID, ...] | None = None
