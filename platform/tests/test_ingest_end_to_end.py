"""Upload through the API, answer through the real gateway, delete, and look everywhere.
The model layer is the test's own, with stub connections."""

import asyncio
import json
import secrets
import subprocess
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from pelorant_platform.core.db import Database
from pelorant_platform.core.scope import SystemScope
from pelorant_platform.core.settings import REPO_ROOT, Settings
from pelorant_platform.files.store import ObjectStore
from qdrant_client import QdrantClient

from tests.ingest_support import Domain, StubModels, free_port, run_worker
from tests.ingest_support import app_api as app_api
from tests.ingest_support import domain as domain
from tests.ingest_support import qdrant as qdrant
from tests.ingest_support import stub_models as stub_models
from tests.support import World

GATEWAY = REPO_ROOT / "target" / "debug" / "pelorant-gateway"


@dataclass
class Gateway:
    url: str
    log: Path

    async def ask(self, domain: Domain, question: str) -> str:
        member = domain.tenant.users["member"]
        token = (await domain.api.sign_in(member.email))["gateway_token"]
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                f"{self.url}/v1/ask",
                headers={"Authorization": f"Bearer {token}"},
                json={"domain_id": str(domain.tenant.domain), "question": question},
            )
        assert response.status_code == 200, response.text
        return response.text


@pytest.fixture
async def gateway(settings: Settings, stub_models: StubModels, tmp_path: Path) -> AsyncIterator[Gateway]:
    if not GATEWAY.exists():
        pytest.skip("build the gateway first: cargo build -p pelorant-gateway")
    port, folder = free_port(), settings.secrets_dir
    log = tmp_path / "gateway.log"
    with log.open("wb") as out:
        process = subprocess.Popen(  # noqa: S603, ASYNC220 (our own binary, in a test)
            [str(GATEWAY)],
            env={
                "PELORANT_GATEWAY_ADDR": f"127.0.0.1:{port}",
                "PELORANT_DATABASE_URL": f"postgres://pelorant_app@{settings.db_host}:{settings.db_port}/{settings.db_name}",
                "PELORANT_DATABASE_PASSWORD_FILE": str(folder / "postgres_app"),
                "PELORANT_QDRANT_URL": "http://127.0.0.1:56334",
                "PELORANT_QDRANT_KEY_FILE": str(folder / "qdrant_key"),
                "PELORANT_S3_URL": settings.s3_endpoint,
                "PELORANT_S3_BUCKET": settings.s3_bucket,
                "PELORANT_S3_ACCESS_FILE": str(folder / "s3_access"),
                "PELORANT_S3_SECRET_FILE": str(folder / "s3_secret"),
                "PELORANT_OBJECT_MASTER_KEY_FILE": str(folder / "object_master_key"),
                "PELORANT_MODELS_URL": stub_models.url,
                "MODELS_TOKEN_FILE": str(folder / "models_token"),
                "PELORANT_TOKEN_PUBLIC_KEY_FILE": str(folder / "token_public"),
                "RUST_LOG": "debug",
            },
            stdout=out,
            stderr=out,
        )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(200):
            await asyncio.sleep(0.05)
            try:
                if httpx.get(f"{url}/readyz", timeout=2).status_code == 200:  # noqa: ASYNC210
                    break
            except httpx.HTTPError:
                continue
        yield Gateway(url, log)
    finally:
        process.terminate()
        process.wait(10)


async def everywhere(
    marker: str, settings: Settings, world: World, qdrant: QdrantClient, models: StubModels, domain: Domain
) -> list[str]:
    """Every place that still holds the marker."""
    found = []
    tables = await world.sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    for table in tables:
        name = table[0]
        if await world.scalar(f"SELECT count(*) FROM {name} t WHERE t::text ILIKE :m", m=f"%{marker}%"):  # noqa: S608
            found.append(f"database: {name}")
    if qdrant.collection_exists(models.collection):
        points, _ = qdrant.scroll(models.collection, limit=10_000, with_payload=True)
        found += [f"qdrant: {p.id}" for p in points if marker in json.dumps(p.payload).lower()]
    store = ObjectStore(settings)
    database = Database(settings.app_url())
    try:
        async with database.system_session(SystemScope(domain.tenant.org_id)) as conn:
            files = await store.for_org(conn, domain.tenant.org_id)
            for page in store.client.get_paginator("list_objects_v2").paginate(
                Bucket=store.bucket, Prefix=f"org/{domain.tenant.org_id}/"
            ):
                for item in page.get("Contents", []):
                    if marker.encode() in (await files.get(item["Key"])).lower():
                        found.append(f"file: {item['Key'].split('/')[2]}")
    finally:
        await database.close()
    return found


async def test_an_uploaded_document_is_answered_from_and_then_gone_for_good_stubbed(
    domain: Domain,
    settings: Settings,
    stub_models: StubModels,
    gateway: Gateway,
    world: World,
    qdrant: QdrantClient,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    caplog.set_level("DEBUG", logger="pelorant")
    marker = f"zqx{secrets.token_hex(6)}"
    text = f"# {marker} leave\n\nParental leave is 18 weeks and the {marker} form is needed.\n"
    other = "# Travel\n\nBook rail travel early.\n"
    document_id = await domain.add(f"{marker}.md", text, title=f"Leave {marker}")
    await domain.add("travel.md", other)
    logs = []
    logs.append(run_worker(settings, stub_models).stderr)
    made = await domain.post("/releases", {"note": ""}, status=202)
    logs.append(run_worker(settings, stub_models).stderr)
    await domain.post(f"/releases/{made['release_id']}/promote", {})

    answered = await gateway.ask(domain, "How many weeks is parental leave?")
    assert str(document_id) in answered, answered
    assert marker in answered.lower(), "the passage the answer cites reached the person"
    for _ in range(100):  # the trace is written after the answer
        if await world.scalar("SELECT count(*) FROM traces WHERE org_id = :o", o=domain.tenant.org_id):
            break
        await asyncio.sleep(0.1)
    before = await everywhere(marker, settings, world, qdrant, stub_models, domain)
    assert {
        "database: documents",
        "database: chunks",
        "file: original",
        "file: parsed",
        "file: prompt",
    } <= set(before), before

    gone = await domain.api.call(
        "DELETE", f"{domain.url}/documents/{document_id}", domain.owner, {"reason": "asked to"}
    )
    assert gone.status_code == 202, gone.text
    # Blocked from the next question on, before any purge has run.
    at_once = await gateway.ask(domain, "How many weeks is parental leave, again?")
    assert marker not in at_once.lower(), at_once
    assert str(document_id) not in at_once, at_once
    logs.append(run_worker(settings, stub_models, crash="store:keeps-trace-texts").stderr)
    assert "left_trace_files" in logs[-1], "a file still there is not deleted"
    [deletion] = await domain.get("/deletions")
    assert deletion["purged_at"] is None
    await world.sql("UPDATE jobs SET run_after = now() WHERE org_id = :o", o=domain.tenant.org_id)
    logs.append(run_worker(settings, stub_models).stderr)

    [deletion] = await domain.get("/deletions")
    assert deletion["purged_at"] is not None
    assert deletion["removed"]["traces_scrubbed"] == 1
    assert (deletion["removed"]["test_questions"], deletion["removed"]["test_set_copies"]) == (0, 0)
    left = await everywhere(marker, settings, world, qdrant, stub_models, domain)
    print(
        "LEFT", left, await world.sql("SELECT record FROM traces d WHERE d::text ILIKE :m", m=f"%{marker}%")
    )
    assert left == []
    assert (
        await domain.api.client.get(f"{domain.url}/documents/{document_id}", headers=domain.owner)
    ).status_code == 404
    record = await world.scalar(
        "SELECT record FROM traces WHERE org_id = :o ORDER BY started_at LIMIT 1", o=domain.tenant.org_id
    )
    assert record["amended"][0]["reason"] == "document_deleted"
    assert {w["values"]["title"] for w in record["why"] if "title" in w["values"]} == {"a deleted document"}
    logs += [gateway.log.read_text(), stub_models.log.read_text(), caplog.text]
    assert all(marker not in said.lower() for said in logs), "a log quotes the document"
    # The same ID can be used for a new document.
    again = await domain.upload(f"{marker}.md", b"Nothing to do with it.")
    assert again.status_code == 202
    assert again.json()["document_id"] != document_id
