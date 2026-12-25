"""One request: one transaction, with the caller's roles and grant read from Postgres inside it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import audit
from .db import Database
from .errors import Forbidden, NotFound, Unauthorised
from .permissions import Level, RoleAssignment, Subject, authorize, matrix
from .scope import _issue
from .tokens import Identity


@dataclass
class RequestContext:
    conn: AsyncConnection
    user_id: UUID
    name: str
    email: str
    platform_admin: bool
    org_id: UUID | None  # the organisation being acted in
    roles: frozenset[RoleAssignment]
    grant_id: UUID | None
    session_id: UUID
    _grant_logged: set[str] = field(default_factory=set)

    @property
    def subject(self) -> Subject:
        return Subject(self.platform_admin, self.roles, self.grant_id is not None)

    @property
    def org(self) -> UUID:
        if self.org_id is None:
            raise NotFound
        return self.org_id

    def require_platform_admin(self) -> None:
        """For platform-wide settings and records, which contracts/permissions.json has no action for."""
        if not self.platform_admin:
            raise Forbidden

    async def require(self, action: str, domain_id: UUID | None = None, *, aggregate: bool = False) -> Level:
        """Allow the action or raise. `aggregate=True` marks a caller that returns numbers only."""
        level = authorize(self.subject, action, domain_id)
        allowed = level in (Level.FULL, Level.READABLE) or (aggregate and level is Level.AGGREGATE)
        if not allowed:
            raise Forbidden
        if self.grant_id is not None and matrix().actions[action]["platform_admin"] == "grant":
            await self._log_grant_use(action)
        return level

    async def _log_grant_use(self, action: str) -> None:
        if action in self._grant_logged:
            return
        self._grant_logged.add(action)
        await audit.record(
            self.conn,
            org_id=self.org_id,
            actor_id=self.user_id,
            action="grant.use",
            object_kind="action",
            object_id=action,
            grant_id=self.grant_id,
        )

    async def require_domain(self, action: str, domain_id: UUID) -> Level:
        """Like `require`, but a domain the caller may not even see is simply not found."""
        exists = await self.conn.execute(
            text("SELECT 1 FROM domains WHERE org_id = :o AND domain_id = :d"),
            {"o": self.org, "d": domain_id},
        )
        if not exists.first() or authorize(self.subject, "domain.read", domain_id) is Level.NO:
            raise NotFound
        return await self.require(action, domain_id)


@asynccontextmanager
async def request_context(
    db: Database, identity: Identity, org_id: UUID | None = None
) -> AsyncIterator[RequestContext]:
    """`org_id` names an organisation the caller asked for; None means their own.

    A member may only name their own. A platform admin may name any that exists,
    and still sees no content without a grant, because the database refuses it.
    """
    if org_id is not None and identity.org_id is not None and org_id != identity.org_id:
        raise NotFound
    target = org_id or identity.org_id
    async with db.session(_issue(identity.user_id, target)) as conn:
        user = (
            await conn.execute(
                text(
                    "SELECT org_id, name, email, platform_admin, active FROM users u WHERE user_id = :u "
                    "AND EXISTS (SELECT 1 FROM auth_sessions s WHERE s.auth_session_id = :s AND s.user_id = u.user_id)"
                ),
                {"u": identity.user_id, "s": identity.session_id},
            )
        ).first()
        if user is None or not user.active or user.org_id != identity.org_id:
            raise Unauthorised
        roles: frozenset[RoleAssignment] = frozenset()
        grant_id = None
        if user.platform_admin:
            if target is not None:
                found = await conn.execute(text("SELECT 1 FROM orgs WHERE org_id = :o"), {"o": target})
                if not found.first():
                    raise NotFound
                grant_id = (await conn.execute(text("SELECT assay_grant()"))).scalar()
        else:
            rows = await conn.execute(
                text("SELECT role, domain_id FROM role_assignments WHERE org_id = :o AND user_id = :u"),
                {"o": target, "u": identity.user_id},
            )
            roles = frozenset((r.role, r.domain_id) for r in rows)
        yield RequestContext(
            conn,
            identity.user_id,
            user.name,
            user.email,
            user.platform_admin,
            target,
            roles,
            grant_id,
            identity.session_id,
        )
