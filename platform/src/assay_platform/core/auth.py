"""Sign-in, refresh and sign-out.

A rotated refresh token stays in the table marked revoked. Presenting it again
means two holders, so every session of that user is deleted: the schema has no
family column, so this is the smallest set that surely contains the family.
Sign-out and reuse delete rows, so `revoked_at` only ever means "rotated".
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import audit
from .db import Database
from .errors import Unauthorised
from .passwords import verify_password
from .scope import _issue
from .tokens import ACCESS_SECONDS, Identity, TokenKeys, new_refresh_token, refresh_hash

REFRESH_LIFETIME = timedelta(days=14)


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    gateway_token: str | None  # platform admins can't ask questions, so they get none
    refresh_token: str
    expires_in: int


def normalise_email(email: str) -> str:
    return email.strip().lower()


async def _lock_user(conn: AsyncConnection, user_id: UUID) -> None:
    # Serialises rotation, sign-out and reuse for one user. Without it, a revocation
    # could miss a token another transaction is still inserting.
    await conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"auth:{user_id}"}
    )


async def _open_session(
    conn: AsyncConnection, keys: TokenKeys, user_id: UUID, org_id: UUID | None
) -> TokenPair:
    session_id, refresh = uuid7(), new_refresh_token()
    await conn.execute(
        text(
            "INSERT INTO auth_sessions (org_id, auth_session_id, user_id, token_sha256, expires_at) "
            "VALUES (:org, :sid, :usr, :hash, :expires)"
        ),
        {
            "org": org_id,
            "sid": session_id,
            "usr": user_id,
            "hash": refresh_hash(refresh),
            "expires": datetime.now(UTC) + REFRESH_LIFETIME,
        },
    )
    identity = Identity(user_id, org_id, session_id)
    return TokenPair(
        access_token=keys.issue(identity, "platform"),
        gateway_token=keys.issue(identity, "gateway") if org_id else None,
        refresh_token=refresh,
        expires_in=ACCESS_SECONDS,
    )


async def sign_in(db: Database, keys: TokenKeys, email: str, password: str) -> TokenPair:
    found = await db.sign_in_lookup(normalise_email(email))
    matched = await verify_password(found.password_hash if found else None, password)
    if not matched or found is None:
        raise Unauthorised("The email or password is wrong.", code="bad_credentials")
    async with db.session(_issue(found.user_id, found.org_id)) as conn:
        await _lock_user(conn, found.user_id)
        await conn.execute(text("DELETE FROM auth_sessions WHERE expires_at < now()"))
        return await _open_session(conn, keys, found.user_id, found.org_id)


async def refresh(db: Database, keys: TokenKeys, token: str) -> TokenPair:
    found = await db.refresh_lookup(refresh_hash(token))
    if found is None or found.expires_at <= datetime.now(UTC):
        raise Unauthorised
    async with db.session(_issue(found.user_id, found.org_id)) as conn:
        await _lock_user(conn, found.user_id)
        rotated = await conn.execute(
            text(
                "UPDATE auth_sessions SET revoked_at = now() WHERE auth_session_id = :sid AND revoked_at IS NULL"
            ),
            {"sid": found.auth_session_id},
        )
        if rotated.rowcount == 1:
            return await _open_session(conn, keys, found.user_id, found.org_id)
        # Either reuse, or the row vanished while we waited for the lock (signed out).
        still_there = await conn.execute(
            text("SELECT 1 FROM auth_sessions WHERE auth_session_id = :sid"), {"sid": found.auth_session_id}
        )
        if still_there.first():
            await conn.execute(text("DELETE FROM auth_sessions WHERE user_id = :u"), {"u": found.user_id})
            await audit.record(
                conn,
                org_id=found.org_id,
                actor_id=found.user_id,
                action="auth.refresh_reuse",
                object_kind="user",
                object_id=str(found.user_id),
            )
    # Raised after the block, so the revocation above is committed.
    raise Unauthorised


async def sign_out(db: Database, token: str) -> None:
    """Always succeeds, so it says nothing about whether a token was real."""
    found = await db.refresh_lookup(refresh_hash(token))
    if found is None:
        return
    async with db.session(_issue(found.user_id, found.org_id)) as conn:
        await _lock_user(conn, found.user_id)
        # A rotated token stays behind, so that reusing it is still noticed.
        await conn.execute(
            text("DELETE FROM auth_sessions WHERE auth_session_id = :sid AND revoked_at IS NULL"),
            {"sid": found.auth_session_id},
        )
