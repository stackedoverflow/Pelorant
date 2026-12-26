"""The file store refusing: nothing looks ready without its text, and nothing counts as deleted
while it is still there. The failures are put in at the store's own client."""

from collections.abc import Callable
from typing import Any

import pytest
from botocore.exceptions import ClientError  # type: ignore[import-untyped]
from pelorant_platform.ingest.work import Services, run_one

from tests.ingest_support import Domain, drain
from tests.ingest_support import app_api as app_api
from tests.ingest_support import domain as domain
from tests.ingest_support import services as services
from tests.ingest_support import stub_models as stub_models
from tests.support import World


def refuse(client: Any, operation: str, monkeypatch: pytest.MonkeyPatch, key_holds: str = "") -> None:
    real: Callable[..., Any] = getattr(client, operation)

    def fail(**kwargs: Any) -> Any:
        if key_holds in kwargs.get("Key", ""):
            raise ClientError({"Error": {"Code": "InternalError", "Message": "no volumes left"}}, operation)
        return real(**kwargs)

    monkeypatch.setattr(client, operation, fail)


async def test_an_original_that_cannot_be_stored_leaves_no_document_stubbed(
    domain: Domain, services: Services, monkeypatch: pytest.MonkeyPatch, world: World
) -> None:
    from pelorant_platform.files.store import ObjectStore

    first = await domain.upload("a.md", b"first")  # so that the app's store exists
    assert first.status_code == 202
    store: ObjectStore = domain.api.client._transport.app.state.ingest.store  # type: ignore[attr-defined]
    refuse(store.client, "put_object", monkeypatch)
    failed = await domain.upload("leave.md", b"# Leave\n\nEighteen weeks.\n")
    assert failed.status_code == 500, failed.text
    monkeypatch.undo()
    assert [d["external_id"] for d in (await domain.get("/documents"))["items"]] == ["a.md"]
    assert await world.scalar("SELECT count(*) FROM jobs WHERE org_id = :o", o=domain.tenant.org_id) == 1
    assert (await domain.upload("leave.md", b"# Leave\n\nEighteen weeks.\n")).status_code == 202


@pytest.mark.parametrize("operation", ["put_object", "get_object"])
async def test_a_parse_that_cannot_reach_the_store_is_not_ready_and_is_retried_stubbed(
    operation: str, domain: Domain, services: Services, monkeypatch: pytest.MonkeyPatch, world: World
) -> None:
    await drain(services)  # earlier tests' jobs, so that the next one claimed is ours
    document_id = await domain.add("leave.md", "# Leave\n\nEighteen weeks.\n")
    refuse(
        services.store.client,
        operation,
        monkeypatch,
        "/parsed/" if operation == "put_object" else "/original/",
    )
    assert await run_one(services)
    assert (await domain.get(f"/documents/{document_id}"))["state"] != "ready"
    for table in ("parsed_versions", "chunks"):
        assert (
            await world.scalar(f"SELECT count(*) FROM {table} WHERE org_id = :o", o=domain.tenant.org_id) == 0  # noqa: S608
        )
    job = "SELECT state || ' ' || attempts || ' ' || coalesce(error, '') FROM jobs WHERE org_id = :o AND kind = :k"
    assert await world.scalar(job, o=domain.tenant.org_id, k="document.parse") == "queued 1 internal"
    monkeypatch.undo()
    await world.sql("UPDATE jobs SET run_after = now() WHERE org_id = :o", o=domain.tenant.org_id)
    await drain(services)
    assert (await domain.get(f"/documents/{document_id}"))["state"] == "ready"


@pytest.mark.parametrize("operation", ["delete_object", "list_objects_v2"])
async def test_a_purge_that_cannot_reach_the_store_is_not_finished_stubbed(
    operation: str, domain: Domain, services: Services, monkeypatch: pytest.MonkeyPatch, world: World
) -> None:
    document_id = await domain.add("leave.md", "# Leave\n\nEighteen weeks.\n")
    await drain(services)
    url = f"{domain.url}/documents/{document_id}"
    assert (await domain.api.call("DELETE", url, domain.owner, {"reason": "r"})).status_code == 202
    if operation == "delete_object":
        refuse(services.store.client, operation, monkeypatch)
    else:

        def broken(_: str) -> None:
            raise ClientError({"Error": {"Code": "InternalError"}}, "ListObjectsV2")

        monkeypatch.setattr(services.store.client, "get_paginator", broken)
    assert await run_one(services)
    job = "SELECT state || ' ' || attempts || ' ' || coalesce(error, '') FROM jobs WHERE org_id = :o AND kind = :k"
    assert await world.scalar(job, o=domain.tenant.org_id, k="document.purge") == "queued 1 internal"
    [deletion] = await domain.get("/deletions")
    assert (deletion["purged_at"], deletion["removed"]) == (None, None)
    monkeypatch.undo()
    await world.sql("UPDATE jobs SET run_after = now() WHERE org_id = :o", o=domain.tenant.org_id)
    await drain(services)
    [deletion] = await domain.get("/deletions")
    assert deletion["purged_at"] is not None
    assert deletion["removed"]["files"] == 3


JOB = "SELECT state || ' ' || coalesce(error, '') FROM jobs WHERE org_id = :o AND kind = :k"


async def ignored(*_: object, **__: object) -> None:
    """A store that says it did as it was told, and did nothing."""


async def test_a_deletion_the_vector_store_only_claims_to_have_done_is_not_finished_stubbed(
    domain: Domain, services: Services, monkeypatch: pytest.MonkeyPatch, world: World
) -> None:
    document_id = await domain.add("leave.md", "# Leave\n\nEighteen weeks.\n")
    await drain(services)
    assert (await domain.release(services))["state"] == "ready"
    url = f"{domain.url}/documents/{document_id}"
    assert (await domain.api.call("DELETE", url, domain.owner, {"reason": "r"})).status_code == 202
    monkeypatch.setattr(services.vectors, "delete_document", ignored)
    assert await run_one(services)
    assert await world.scalar(JOB, o=domain.tenant.org_id, k="document.purge") == "queued left_vectors"
    [deletion] = await domain.get("/deletions")
    assert (deletion["purged_at"], deletion["removed"]) == (None, None)
    monkeypatch.undo()
    await world.sql("UPDATE jobs SET run_after = now() WHERE org_id = :o", o=domain.tenant.org_id)
    await drain(services)
    [deletion] = await domain.get("/deletions")
    assert deletion["purged_at"] is not None
    assert deletion["removed"]["vectors"] == 1


async def test_a_release_whose_passages_did_not_all_arrive_is_not_ready_stubbed(
    domain: Domain, services: Services, monkeypatch: pytest.MonkeyPatch, world: World
) -> None:
    await domain.add("leave.md", "# Leave\n\nEighteen weeks.\n")
    await drain(services)
    monkeypatch.setattr(services.vectors, "upsert", ignored)
    release = await domain.release(services)
    assert release["state"] == "building"
    assert await world.scalar(JOB, o=domain.tenant.org_id, k="index.build") == "queued count_mismatch"
    refused = await domain.api.call(
        "POST", f"{domain.url}/releases/{release['release_id']}/promote", domain.owner, {}
    )
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "not_built")
    monkeypatch.undo()
    await world.sql("UPDATE jobs SET run_after = now() WHERE org_id = :o", o=domain.tenant.org_id)
    await drain(services)
    assert (await domain.get(f"/releases/{release['release_id']}"))["state"] == "ready"
