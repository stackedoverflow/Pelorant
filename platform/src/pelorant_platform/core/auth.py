"""Sign-in, refresh, sign-out and password change (contracts/scope.md).

A family is one sign-in and every token rotated from it. A rotated token stays in
the table marked revoked; presenting it again means two holders, so the family is
deleted. Sign-out deletes a family too, so `revoked_at` only ever means "rotated".
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import audit
from .context import RequestContext
from .db import Database
from .errors import Invalid, Unauthorised
from .limits import SignInLimiter
from .passwords import hash_password, verify_password
from .scope import _issue
from .tokens import ACCESS_SECONDS, Identity, TokenKeys, new_refresh_token, refresh_hash

REFRESH_LIFETIME = timedelta(days=14)
FAMILY_LIFETIME = timedelta(days=90)


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    gateway_token: str | None  # platform admins can't ask questions, so they get none
    refresh_token: str
    expires_in: int


def normalise_email(email: str) -> str:
    return email.strip().lower()


async def lock_user(conn: AsyncConnection, user_id: UUID) -> None:
    # Serialises rotation, sign-out and reuse for one user. Without it, a revocation
    # could miss a token another transaction is still inserting.
    await conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"auth:{user_id}"}
    )


async def _open_session(
    conn: AsyncConnection,
    keys: TokenKeys,
    user_id: UUID,
    org_id: UUID | None,
    family: tuple[UUID, datetime] | None = None,
) -> TokenPair:
    """`family` is given when rotating; a sign-in starts a new one."""
    session_id, refresh = uuid7(), new_refresh_token()
    now = datetime.now(UTC)
    family_id, started = family or (uuid7(), now)
    await conn.execute(
        text(
            "INSERT INTO auth_sessions (org_id, auth_session_id, user_id, family_id, family_started_at, "
            "token_sha256, expires_at) VALUES (:org, :sid, :usr, :family, :started, :hash, :expires)"
        ),
        {
            "org": org_id,
            "sid": session_id,
            "usr": user_id,
            "family": family_id,
            "started": started,
            "hash": refresh_hash(refresh),
            "expires": min(now + REFRESH_LIFETIME, started + FAMILY_LIFETIME),
        },
    )
    identity = Identity(user_id, org_id, session_id)
    return TokenPair(
        access_token=keys.issue(identity, "platform"),
        gateway_token=keys.issue(identity, "gateway") if org_id else None,
        refresh_token=refresh,
        expires_in=ACCESS_SECONDS,
    )


async def _current_hash(conn: AsyncConnection, email: str, user_id: UUID) -> str | None:
    """The hash as it is now, or None if the account has been turned off."""
    value: str | None = (
        await conn.execute(
            text("SELECT password_hash FROM pelorant_sign_in_lookup(:e) WHERE user_id = :u"),
            {"e": email, "u": user_id},
        )
    ).scalar()
    return value


def _wrong_credentials() -> Unauthorised:
    return Unauthorised("The email or password is wrong.", code="bad_credentials")


async def sign_in(
    db: Database, keys: TokenKeys, limiter: SignInLimiter, email: str, password: str, address: str | None
) -> TokenPair:
    email = normalise_email(email)
    taken = limiter.take(email, address)
    found = await db.sign_in_lookup(email)
    matched = await verify_password(found.password_hash if found else None, password)
    if not matched or found is None:
        raise _wrong_credentials()
    async with db.session(_issue(found.user_id, found.org_id)) as conn:
        await lock_user(conn, found.user_id)
        # A password change or deactivation may have finished while we were verifying.
        # Both end sessions, and this one must not be opened after they did.
        if await _current_hash(conn, email, found.user_id) != found.password_hash:
            raise _wrong_credentials()
        # Rotated tokens are kept as long as their family could live, to notice reuse.
        await conn.execute(
            text(
                "DELETE FROM auth_sessions WHERE family_started_at < :dead "
                "OR (revoked_at IS NULL AND expires_at < now())"
            ),
            {"dead": datetime.now(UTC) - FAMILY_LIFETIME},
        )
        pair = await _open_session(conn, keys, found.user_id, found.org_id)
    limiter.give_back(taken, email, address)
    return pair


async def _end_family(conn: AsyncConnection, family_id: UUID) -> int:
    result = await conn.execute(text("DELETE FROM auth_sessions WHERE family_id = :f"), {"f": family_id})
    return result.rowcount


async def refresh(db: Database, keys: TokenKeys, token: str) -> TokenPair:
    found = await db.refresh_lookup(refresh_hash(token))
    if found is None:
        raise Unauthorised
    async with db.session(_issue(found.user_id, found.org_id)) as conn:
        await lock_user(conn, found.user_id)
        # Read again under the lock: it may have been rotated or signed out while we waited.
        row = (
            await conn.execute(
                text("SELECT revoked_at, expires_at FROM auth_sessions WHERE auth_session_id = :sid"),
                {"sid": found.auth_session_id},
            )
        ).first()
        if row is None:
            pass
        elif row.revoked_at is not None:
            # Reuse counts even after the token's own expiry: the family may still be alive.
            await _end_family(conn, found.family_id)
            await audit.record(
                conn,
                org_id=found.org_id,
                actor_id=found.user_id,
                action="auth.refresh_reuse",
                object_kind="session_family",
                object_id=str(found.family_id),
            )
        elif datetime.now(UTC) < min(row.expires_at, found.family_started_at + FAMILY_LIFETIME):
            await conn.execute(
                text("UPDATE auth_sessions SET revoked_at = now() WHERE auth_session_id = :sid"),
                {"sid": found.auth_session_id},
            )
            return await _open_session(
                conn, keys, found.user_id, found.org_id, (found.family_id, found.family_started_at)
            )
    # Raised after the block, so the deletion above is committed.
    raise Unauthorised


async def sign_out(db: Database, token: str) -> None:
    """End the token's family. Always succeeds, so it says nothing about whether a token was real."""
    found = await db.refresh_lookup(refresh_hash(token))
    if found is None:
        return
    async with db.session(_issue(found.user_id, found.org_id)) as conn:
        await lock_user(conn, found.user_id)
        await _end_family(conn, found.family_id)


async def sign_out_everywhere(ctx: RequestContext) -> None:
    await lock_user(ctx.conn, ctx.user_id)
    await ctx.conn.execute(text("SELECT pelorant_end_sessions(:u)"), {"u": ctx.user_id})
    await audit.record(
        ctx.conn,
        org_id=ctx.org_id,
        actor_id=ctx.user_id,
        action="auth.sign_out_everywhere",
        object_kind="user",
        object_id=str(ctx.user_id),
    )


async def change_password(ctx: RequestContext, limiter: SignInLimiter, current: str, new: str) -> None:
    """Keeps the session that asked and ends every other one."""
    email = normalise_email(ctx.email)
    taken = limiter.take(email)
    await lock_user(ctx.conn, ctx.user_id)
    if not await verify_password(await _current_hash(ctx.conn, email, ctx.user_id), current):
        raise Invalid("The current password is wrong.", code="wrong_password")
    limiter.give_back(taken, email)
    await ctx.conn.execute(text("SELECT pelorant_set_own_password(:h)"), {"h": await hash_password(new)})
    await ctx.conn.execute(
        text(
            "DELETE FROM auth_sessions WHERE user_id = :u AND family_id <> "
            "(SELECT family_id FROM auth_sessions WHERE auth_session_id = :sid)"
        ),
        {"u": ctx.user_id, "sid": ctx.session_id},
    )
    await audit.record(
        ctx.conn,
        org_id=ctx.org_id,
        actor_id=ctx.user_id,
        action="auth.password_change",
        object_kind="user",
        object_id=str(ctx.user_id),
    )
