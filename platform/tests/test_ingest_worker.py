"""`kill -9` at every stage, then a restart: the job finishes, nothing is doubled and no text is
embedded twice. The worker is its own process; only the model layer is a stub."""

import asyncio
import os
import signal
import sys
from pathlib import Path
from typing import Any

import pytest
from pelorant_platform.core.settings import REPO_ROOT, Settings
from pelorant_platform.ingest.work import KINDS, Services, _handlers, run_one
from qdrant_client import QdrantClient

from tests.ingest_support import Domain, StubModels, run_worker
from tests.ingest_support import app_api as app_api
from tests.ingest_support import domain as domain
from tests.ingest_support import qdrant as qdrant
from tests.ingest_support import services as services
from tests.ingest_support import stub_models as stub_models
from tests.support import World


# Two sections, so that there are two passages and two batches can be told apart.
def section(title: str, said: str) -> str:
    return f"# {title}\n\n" + "".join(f"{said} under rule {n}. " for n in range(40)) + "\n\n"


TEXT = section("Leave", "Staff get parental leave") + section("Carers", "Carers get days off")


async def test_the_worker_as_shipped_parses_an_upload_stubbed(
    domain: Domain, settings: Settings, stub_models: StubModels
) -> None:
    document_id = await domain.add("leave.md", TEXT)
    env = os.environ | {"PELORANT_SECRETS_DIR": str(settings.secrets_dir)}
    worker = await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "pelorant_platform.core.cli", "work", "--without", "eval.run"),
        env=env,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(60):
            while (await domain.get(f"/documents/{document_id}"))["state"] != "ready":
                assert worker.returncode is None, "the worker stopped"
                await asyncio.sleep(0.2)
    finally:
        if worker.returncode is None:
            worker.terminate()
        await worker.wait()


async def test_a_worker_leaves_the_kinds_it_was_not_given_stubbed(domain: Domain, services: Services) -> None:
    document_id = await domain.add("leave.md", TEXT)
    services.kinds = ["eval.run"]
    assert not await run_one(services)
    assert (await domain.get(f"/documents/{document_id}"))["state"] == "waiting"
    services.kinds = KINDS
    assert await run_one(services)
    assert (await domain.get(f"/documents/{document_id}"))["state"] == "ready"


def test_every_kind_of_job_has_a_handler_and_a_service_that_takes_it() -> None:
    assert set(_handlers()) == set(KINDS)
    compose = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
    readers = compose.split("\n  worker:\n")[1].split("\n\n")[0]
    evaluators = compose.split("\n  evaluator:\n")[1].split("\n\n")[0]
    assert '"--without", "eval.run"]' in readers
    assert '"--only", "eval.run"]' in evaluators
    # The key that signs people in stays away from whatever reads uploaded files.
    assert '"./.data/secrets/gateway:/secrets:ro"' in readers


async def counts(world: World, domain: Domain) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for table in ("parsed_versions", "chunks", "embeddings"):
        found[table] = await world.scalar(
            f"SELECT count(*) FROM {table} WHERE org_id = :o",  # noqa: S608
            o=domain.tenant.org_id,
        )
    return found


def points(qdrant: QdrantClient, models: StubModels, domain: Domain) -> int:
    from qdrant_client import models as q

    tenant = f"{domain.tenant.org_id}:{domain.tenant.domain}"
    where = q.Filter(must=[q.FieldCondition(key="tenant", match=q.MatchValue(value=tenant))])
    if not qdrant.collection_exists(models.collection):
        return 0
    return qdrant.count(models.collection, count_filter=where, exact=True).count


async def crash_then_finish(
    settings: Settings, models: StubModels, point: str, embed_log: Path, kind: str, world: World
) -> None:
    died = run_worker(settings, models, crash=point, embed_log=embed_log)
    assert died.returncode == -signal.SIGKILL, (died.returncode, died.stderr[-2000:])
    state = await world.scalar(
        "SELECT state FROM jobs WHERE kind = :k ORDER BY created_at DESC LIMIT 1", k=kind
    )
    assert state == "running", "it died in the middle of the job"
    await asyncio.sleep(2.2)  # its lease runs out
    done = run_worker(settings, models, embed_log=embed_log)
    assert done.returncode == 0 or done.returncode == -signal.SIGINT, done.stderr[-2000:]
    state = await world.scalar(
        "SELECT state FROM jobs WHERE kind = :k ORDER BY created_at DESC LIMIT 1", k=kind
    )
    assert state == "done", done.stderr[-2000:]


@pytest.mark.parametrize("point", ["parse:parsed", "parse:files", "parse:committed"])
async def test_a_killed_parse_runs_again_and_doubles_nothing_stubbed(
    point: str, domain: Domain, settings: Settings, stub_models: StubModels, world: World, tmp_path: Path
) -> None:
    await domain.add("leave.md", TEXT)
    await crash_then_finish(settings, stub_models, point, tmp_path / "sent", "document.parse", world)
    assert await counts(world, domain) == {"parsed_versions": 2, "chunks": 2, "embeddings": 0}
    attempts = await world.scalar("SELECT attempts FROM jobs WHERE org_id = :o", o=domain.tenant.org_id)
    assert attempts == 2


@pytest.mark.parametrize(
    "point",
    ["index:before-embed", "index:vectors-saved", "index:upserted", "index:second-batch", "index:built"],
)
async def test_a_killed_build_finishes_and_embeds_nothing_twice_stubbed(
    point: str,
    domain: Domain,
    settings: Settings,
    stub_models: StubModels,
    world: World,
    qdrant: QdrantClient,
    tmp_path: Path,
) -> None:
    await domain.add("leave.md", TEXT)
    assert run_worker(settings, stub_models).returncode == 0
    made = await domain.post("/releases", {"note": ""}, status=202)
    sent = tmp_path / "sent"
    await crash_then_finish(settings, stub_models, point, sent, "index.build", world)
    release = await domain.get(f"/releases/{made['release_id']}")
    assert (release["state"], release["passages"]) == ("ready", 2)
    assert await counts(world, domain) == {"parsed_versions": 2, "chunks": 2, "embeddings": 2}
    assert points(qdrant, stub_models, domain) == 2
    lines = sent.read_text().split()
    assert len(lines) == len(set(lines)) == 2, "each passage was sent to the model exactly once"


@pytest.mark.parametrize(
    "point",
    [
        "purge:index",
        "purge:vectors-deleted",
        "purge:passages",
        "purge:embeddings",
        "purge:files",
        "purge:traces",
        "purge:check",
        "purge:done",
    ],
)
async def test_a_killed_purge_finishes_with_the_same_numbers_stubbed(
    point: str,
    domain: Domain,
    settings: Settings,
    stub_models: StubModels,
    world: World,
    qdrant: QdrantClient,
    tmp_path: Path,
) -> None:
    document_id = await domain.add("leave.md", TEXT)
    assert run_worker(settings, stub_models).returncode == 0
    await domain.post("/releases", {"note": ""}, status=202)
    assert run_worker(settings, stub_models).returncode == 0
    gone = await domain.api.call(
        "DELETE", f"{domain.url}/documents/{document_id}", domain.owner, {"reason": "r"}
    )
    assert gone.status_code == 202, gone.text
    await crash_then_finish(settings, stub_models, point, tmp_path / "sent", "document.purge", world)
    [deletion] = await domain.get("/deletions")
    assert deletion["purged_at"] is not None
    assert deletion["removed"] == {
        "files": 3, "passages": 2, "vectors": 2, "stored_embeddings": 2, "traces_scrubbed": 0,
        "test_questions": 0, "test_set_copies": 0,
    }  # fmt: skip
    assert await counts(world, domain) == {"parsed_versions": 0, "chunks": 0, "embeddings": 0}
    assert points(qdrant, stub_models, domain) == 0
