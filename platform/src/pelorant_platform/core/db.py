"""The only door to Postgres. Every transaction carries a scope, set for that transaction alone."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from .scope import Scope, SystemScope

# The third argument of set_config, `true`, is what stops a pooled connection
# carrying one tenant into the next request. All four are always set, so
# nothing is inherited.
_SET_SCOPE = text(
    "SELECT set_config('pelorant.org', :org, true), set_config('pelorant.user', :usr, true), "
    "set_config('pelorant.system', :system, true), set_config('pelorant.groups', :groups, true)"
)


@dataclass(frozen=True)
class SignInRecord:
    user_id: UUID
    org_id: UUID | None
    password_hash: str


@dataclass(frozen=True)
class RefreshRecord:
    auth_session_id: UUID
    user_id: UUID
    org_id: UUID | None
    family_id: UUID
    family_started_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


class Database:
    """Connections as `pelorant_app`, which cannot bypass row security."""

    def __init__(self, url: URL, *, pool_size: int = 5, max_overflow: int = 5) -> None:
        # hide_parameters keeps emails and titles out of exception text and logs.
        self._engine = create_async_engine(
            url, pool_size=pool_size, max_overflow=max_overflow, hide_parameters=True
        )

    async def close(self) -> None:
        await self._engine.dispose()

    @asynccontextmanager
    async def _transaction(
        self, org: UUID | None, user: UUID | None, system: bool, groups: tuple[UUID, ...] | None
    ) -> AsyncIterator[AsyncConnection]:
        async with self._engine.begin() as conn:
            await conn.execute(
                _SET_SCOPE,
                {
                    "org": str(org) if org else "",
                    "usr": str(user) if user else "",
                    "system": "on" if system else "",
                    "groups": ",".join(map(str, groups or ())),
                },
            )
            yield conn

    @asynccontextmanager
    async def session(self, scope: Scope) -> AsyncIterator[AsyncConnection]:
        """One transaction for a verified person. Commits on success, rolls back on any error."""
        if type(scope) is not Scope:
            raise TypeError("session() needs a verified Scope")
        async with self._transaction(scope.org_id, scope.user_id, False, None) as conn:
            yield conn

    @asynccontextmanager
    async def system_session(self, scope: SystemScope) -> AsyncIterator[AsyncConnection]:
        """One transaction for a job worker or eval run. Never call this while serving a person."""
        if type(scope) is not SystemScope:
            raise TypeError("system_session() needs a SystemScope")
        # An empty group list means "no restriction" to the database, so it can't be allowed to
        # mean the same as an eval run that asked to answer with no groups at all.
        if scope.groups is not None and not scope.groups:
            raise ValueError("an eval run that answers as a group needs at least one group")
        async with self._transaction(scope.org_id, None, True, scope.groups) as conn:
            yield conn

    # Signing in happens before an organisation is known. These run one fixed
    # function each, with no scope; there is no general unscoped session.

    async def sign_in_lookup(self, email: str) -> SignInRecord | None:
        async with self._engine.begin() as conn:
            row = (
                await conn.execute(
                    text("SELECT user_id, org_id, password_hash FROM pelorant_sign_in_lookup(:e)"),
                    {"e": email},
                )
            ).first()
        return SignInRecord(row.user_id, row.org_id, row.password_hash) if row else None

    async def refresh_lookup(self, token_sha256: str) -> RefreshRecord | None:
        async with self._engine.begin() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT auth_session_id, user_id, org_id, family_id, family_started_at, expires_at, revoked_at "
                        "FROM pelorant_refresh_lookup(:h)"
                    ),
                    {"h": token_sha256},
                )
            ).first()
        if row is None:
            return None
        return RefreshRecord(**row._mapping)

    async def ping(self) -> None:
        async with self._engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
