"""argon2id, run off the event loop."""

import asyncio

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 12
MAX_LENGTH = 1024
_hasher = PasswordHasher(type=Type.ID)
# Checked when the email is unknown, so both failures cost the same work.
_DUMMY = _hasher.hash("no account has this password")


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


def _verify(stored: str, password: str) -> bool:
    try:
        return _hasher.verify(stored, password)
    except VerificationError, InvalidHashError:
        return False


async def verify_password(stored: str | None, password: str) -> bool:
    matched = await asyncio.to_thread(_verify, stored or _DUMMY, password)
    return matched and stored is not None
