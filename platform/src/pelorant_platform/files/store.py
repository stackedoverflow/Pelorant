"""Files, encrypted per organisation before upload (contracts/scope.md, Files).

Layout: `ASY1`, a 12-byte nonce, ciphertext with tag; the object key is the
associated data. A wrapped data key is a 12-byte nonce then ciphertext with tag,
with the organisation ID (lowercase, hyphenated) as associated data.
"""

import asyncio
import hashlib
import os
from typing import Any, Literal
from uuid import UUID

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from pelorant_platform.core.errors import NotFound
from pelorant_platform.core.settings import Settings

Kind = Literal["original", "parsed", "prompt", "artifact"]
KINDS: tuple[Kind, ...] = ("original", "parsed", "prompt", "artifact")
MAGIC = b"ASY1"
_NONCE = 12


class CorruptObject(Exception):
    """The stored bytes don't decrypt under this organisation's key and this name."""


def wrap_data_key(master: bytes, org_id: UUID, data_key: bytes) -> bytes:
    nonce = os.urandom(_NONCE)
    return nonce + AESGCM(master).encrypt(nonce, data_key, str(org_id).encode())


def unwrap_data_key(master: bytes, org_id: UUID, wrapped: bytes) -> bytes:
    try:
        return AESGCM(master).decrypt(wrapped[:_NONCE], wrapped[_NONCE:], str(org_id).encode())
    except InvalidTag as error:
        raise CorruptObject("the organisation's data key doesn't unwrap") from error


def new_wrapped_key(master: bytes, org_id: UUID) -> bytes:
    return wrap_data_key(master, org_id, AESGCM.generate_key(bit_length=256))


class ObjectStore:
    def __init__(self, settings: Settings) -> None:
        self._master = settings.key("object_master_key")
        self.bucket = settings.s3_bucket
        self.client: Any = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.secret("s3_access"),
            aws_secret_access_key=settings.secret("s3_secret"),
            region_name="us-east-1",
            config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3, "mode": "standard"}),
        )

    async def ensure_bucket(self) -> None:
        try:
            await asyncio.to_thread(self.client.create_bucket, Bucket=self.bucket)
        except ClientError as error:
            if error.response["Error"]["Code"] not in ("BucketAlreadyExists", "BucketAlreadyOwnedByYou"):
                raise

    async def for_org(self, conn: AsyncConnection, org_id: UUID) -> OrgFiles:
        """Row security decides whose key `conn` can read, so it decides whose files these are."""
        wrapped = (
            await conn.execute(text("SELECT data_key_wrapped FROM orgs WHERE org_id = :o"), {"o": org_id})
        ).scalar()
        if wrapped is None:
            raise NotFound
        return OrgFiles(self, org_id, unwrap_data_key(self._master, org_id, wrapped))


class OrgFiles:
    """One organisation's files. It refuses every key outside that organisation."""

    def __init__(self, store: ObjectStore, org_id: UUID, data_key: bytes) -> None:
        self._store = store
        self._cipher = AESGCM(data_key)
        self.org_id = org_id

    def _check(self, key: str) -> str:
        parts = key.split("/")
        if len(parts) != 4 or parts[:2] != ["org", str(self.org_id)] or parts[2] not in KINDS:
            raise NotFound
        return parts[3]

    async def put(self, kind: Kind, plain: bytes) -> str:
        key = f"org/{self.org_id}/{kind}/{hashlib.sha256(plain).hexdigest()}"
        self._check(key)
        nonce = os.urandom(_NONCE)
        body = MAGIC + nonce + self._cipher.encrypt(nonce, plain, key.encode())
        await asyncio.to_thread(self._store.client.put_object, Bucket=self._store.bucket, Key=key, Body=body)
        return key

    async def get(self, key: str) -> bytes:
        digest = self._check(key)

        def read() -> bytes:
            response = self._store.client.get_object(Bucket=self._store.bucket, Key=key)
            data: bytes = response["Body"].read()
            return data

        try:
            body = await asyncio.to_thread(read)
        except ClientError as error:
            if error.response["Error"]["Code"] in ("NoSuchKey", "404"):
                raise NotFound from error
            raise
        if body[:4] != MAGIC:
            raise CorruptObject("not an Pelorant object")
        try:
            plain = self._cipher.decrypt(body[4 : 4 + _NONCE], body[4 + _NONCE :], key.encode())
        except InvalidTag as error:
            raise CorruptObject("the object was changed, moved or written under another key") from error
        if hashlib.sha256(plain).hexdigest() != digest:
            raise CorruptObject("the content doesn't match its name")
        return plain

    async def delete(self, key: str) -> None:
        self._check(key)
        await asyncio.to_thread(self._store.client.delete_object, Bucket=self._store.bucket, Key=key)
