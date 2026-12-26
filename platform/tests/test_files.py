"""Encrypted storage, as contracts/scope.md "Files" describes it."""

import hashlib
import os
from uuid import uuid7

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pelorant_platform.core.db import Database
from pelorant_platform.core.errors import NotFound
from pelorant_platform.core.scope import _issue
from pelorant_platform.core.settings import Settings
from pelorant_platform.files.store import CorruptObject, ObjectStore, OrgFiles, unwrap_data_key

from tests.support import Tenant, World


async def files_for(db: Database, store: ObjectStore, tenant: Tenant) -> OrgFiles:
    async with db.session(_issue(tenant.users["org_admin"].user_id, tenant.org_id)) as conn:
        return await store.for_org(conn, tenant.org_id)


def raw(store: ObjectStore, key: str) -> bytes:
    data: bytes = store.client.get_object(Bucket=store.bucket, Key=key)["Body"].read()
    return data


def overwrite(store: ObjectStore, key: str, body: bytes) -> None:
    store.client.put_object(Bucket=store.bucket, Key=key, Body=body)


async def test_files_are_encrypted_with_the_documented_layout(
    db: Database, world: World, settings: Settings
) -> None:
    tenant = await world.tenant()
    store = ObjectStore(settings)
    files = await files_for(db, store, tenant)
    plain = b"a confidential sentence " * 20
    key = await files.put("original", plain)
    assert key == f"org/{tenant.org_id}/original/{hashlib.sha256(plain).hexdigest()}"
    assert await files.get(key) == plain

    stored = raw(store, key)
    assert stored[:4] == b"ASY1"
    assert b"confidential" not in stored
    # Open it by hand, from the contract alone, with no help from the code under test.
    master = bytes.fromhex(settings.secret("object_master_key"))
    wrapped = await world.scalar("SELECT data_key_wrapped FROM orgs WHERE org_id = :o", o=tenant.org_id)
    data_key = AESGCM(master).decrypt(wrapped[:12], wrapped[12:], str(tenant.org_id).encode())
    assert len(data_key) == 32
    assert AESGCM(data_key).decrypt(stored[4:16], stored[16:], key.encode()) == plain

    await files.put("original", plain)
    assert raw(store, key)[4:16] != stored[4:16], "a fresh nonce for every write"
    await files.delete(key)
    with pytest.raises(NotFound):
        await files.get(key)


async def test_an_organisation_cannot_reach_or_reuse_anothers_files(
    db: Database, world: World, settings: Settings
) -> None:
    mine, theirs = await world.tenant(), await world.tenant()
    store = ObjectStore(settings)
    my_files, their_files = await files_for(db, store, mine), await files_for(db, store, theirs)
    key = await their_files.put("parsed", os.urandom(64))
    for bad in (key, f"org/{mine.org_id}/../{theirs.org_id}/x", "nonsense"):
        with pytest.raises(NotFound):
            await my_files.get(bad)
        with pytest.raises(NotFound):
            await my_files.delete(bad)
    assert await their_files.get(key)

    # Copied under my prefix, it opens with neither my key nor its new name.
    moved = key.replace(str(theirs.org_id), str(mine.org_id))
    overwrite(store, moved, raw(store, key))
    with pytest.raises(CorruptObject):
        await my_files.get(moved)

    # A row the database won't show me can't give me its key.
    async with db.session(_issue(mine.users["org_admin"].user_id, mine.org_id)) as conn:
        with pytest.raises(NotFound):
            await store.for_org(conn, theirs.org_id)


async def test_changes_and_swaps_are_detected(db: Database, world: World, settings: Settings) -> None:
    tenant = await world.tenant()
    store = ObjectStore(settings)
    files = await files_for(db, store, tenant)
    one, two = await files.put("artifact", b"one"), await files.put("artifact", b"two")
    original = raw(store, one)
    for body in (
        original[:-1] + bytes([original[-1] ^ 1]),
        b"XXXX" + original[4:],
        raw(store, two),  # same organisation, wrong name
    ):
        overwrite(store, one, body)
        with pytest.raises(CorruptObject):
            await files.get(one)
    master = settings.key("object_master_key")
    wrapped = await world.scalar("SELECT data_key_wrapped FROM orgs WHERE org_id = :o", o=tenant.org_id)
    with pytest.raises(CorruptObject):
        unwrap_data_key(master, uuid7(), wrapped)
