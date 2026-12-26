"""Deleting a document reaches the test questions that quote it and every stored copy of them
(contracts/releases.md, Deletion). Real gateway, Postgres, Qdrant and files; models stubbed.

A made-up word is planted in the document and in what people wrote about it, a run asks the
questions, the document is deleted and purged, and the word is then looked for everywhere.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from pelorant_platform.core.db import Database
from pelorant_platform.core.jobs import JobWorker
from pelorant_platform.core.settings import Settings
from pelorant_platform.files.store import ObjectStore, OrgFiles
from pelorant_platform.ingest.purge import quotes
from pelorant_platform.ingest.work import Services, run_one
from pelorant_platform.runs import service
from pelorant_platform.runs.testsets import QUOTES_DELETED
from pelorant_platform.store.vectors import Vectors
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.eval_worker import work_one
from tests.eval_world import EvalWorld, import_questions, publish
from tests.ingest_support import QDRANT, StubModels
from tests.ingest_support import stub_models as stub_models
from tests.reads_stack import Publisher, Stack
from tests.support import World
from tests.test_eval_runs import ANSWERS, LEAVE, REFUSES, continue_it, lines, question, run_row, start
from tests.test_ingest_worker import crash_then_finish

MARK = "Zanzibar-Quokka-Rule"
DOCUMENTS = [
    {**LEAVE[0], "text": f"## Leave\nStaff get 18 weeks of parental leave under the {MARK}.\n"},
    {
        "doc_id": "TRAVEL",
        "title": "Travel",
        "version": 1,
        "effective_from": date(2020, 1, 1),
        "access": ["all-staff"],
        "text": "## Travel\nBook trains in second class.\n",
    },
]
TRAVEL = question(
    9,
    text="Which class are trains booked in?",
    key={"type": "id", "value": "second"},
    evidence=[{"doc_id": "TRAVEL", "version": 1, "quote": "second class"}],
)
# Its evidence is in the document, and it quotes the document itself.
QUOTING = question(
    1,
    text=f"How many weeks of parental leave does the {MARK} give?",
    key={"type": "text", "facts": [f"18 weeks, under the {MARK}"]},
    evidence=[{"doc_id": "LEAVE", "version": 1, "quote": f"18 weeks of parental leave under the {MARK}"}],
)
# No evidence anywhere, only a note on why the document doesn't answer, which quotes it.
NEAR = question(
    2,
    text="How many weeks of study leave do staff get?",
    type="unanswerable",
    key={"type": "refusal", "reason": "not_in_sources"},
    evidence=[],
    near_miss={"doc_id": "LEAVE", "reason": f"The {MARK} is about parental leave only."},
)
# Asked as someone who can't open the document, so it never reaches a prompt. The question still
# quotes it, and asking it stored those words.
HIDDEN = question(
    3,
    text=f"What does the {MARK} give?",
    type="access_restricted",
    asker_groups=["hr-team"],
    key={"type": "refusal", "reason": "no_access"},
    evidence=[{"doc_id": "LEAVE", "version": 1, "quote": f"under the {MARK}"}],
)


@dataclass
class Found:
    objects: list[str]
    rows: dict[str, int]


async def everywhere(publisher: Publisher, made: EvalWorld, settings: Settings) -> Found:
    """Every stored object of the organisation, opened, and every row of every table that is its
    own or belongs to no organisation. Other tests share the database, and their words are theirs."""
    org = made.org.tenant.org_id
    store = ObjectStore(settings)
    engine = create_async_engine(settings.owner_url(), poolclass=NullPool)
    objects, rows = [], {}
    try:
        async with engine.connect() as conn:
            files = await store.for_org(conn, org)
            tables = [
                r[0]
                for r in await conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
                )
            ]
            for table in tables:
                count = (
                    await conn.execute(
                        text(
                            f"SELECT count(*) FROM public.{table} x WHERE strpos(x::text, :m) > 0 "  # noqa: S608
                            "AND coalesce(to_jsonb(x) ->> 'org_id', :o) = :o"
                        ),
                        {"m": MARK, "o": str(org)},
                    )
                ).scalar_one()
                if count:
                    rows[table] = count
    finally:
        await engine.dispose()
    pages = store.client.get_paginator("list_objects_v2").paginate(Bucket=store.bucket, Prefix=f"org/{org}/")
    for key in [item["Key"] for page in pages for item in page.get("Contents", [])]:
        if MARK.encode() in await files.get(key):
            objects.append(key.split("/")[2])
    return Found(sorted(objects), rows)


@pytest.fixture(autouse=True)
async def no_job_left(world: World) -> AsyncIterator[None]:
    """The tests of a worker share one queue, and a job left here would be claimed by the next."""
    yield
    await world.sql("DELETE FROM jobs WHERE state IN ('queued', 'running') RETURNING 1")


@pytest.fixture
async def ingest(settings: Settings, programs: Stack, db: Database) -> AsyncIterator[Services]:
    vectors = Vectors(QDRANT, settings.secret("qdrant_key"))
    yield Services(JobWorker(db), ObjectStore(settings), vectors, None, ("document.purge",))  # type: ignore[arg-type]
    await vectors.close()


async def world_of(publisher: Publisher, questions: list[dict[str, Any]]) -> EvalWorld:
    made = await publish(publisher, DOCUMENTS, live=ANSWERS, candidate=REFUSES)
    assert (await import_questions(publisher, made, lines(questions)))["problems"] == []
    return made


async def ran(
    publisher: Publisher, settings: Settings, db: Database, programs: Stack, made: EvalWorld
) -> UUID:
    run_id = await start(publisher, settings, db, made)
    await work_one(db, settings, programs.gateway)
    return run_id


async def document_id(publisher: Publisher, made: EvalWorld, external_id: str) -> UUID:
    found: UUID = await publisher.world.scalar(
        "SELECT document_id FROM documents WHERE org_id = :o AND domain_id = :d AND external_id = :e",
        o=made.org.tenant.org_id,
        d=made.org.tenant.domain,
        e=external_id,
    )
    return found


async def delete(publisher: Publisher, made: EvalWorld) -> UUID:
    target = await document_id(publisher, made, "LEAVE")
    owner = await publisher.api.headers(made.org.user("domain_owner"))
    reply = await publisher.api.call("DELETE", f"{made.base}/documents/{target}", owner, {"reason": "asked"})
    assert reply.status_code == 202, reply.text
    return target


async def removed(publisher: Publisher, target: UUID) -> Any:
    [row] = await publisher.world.sql(
        "SELECT purged_at, removed FROM tombstones WHERE document_id = :d", d=target
    )
    assert row.purged_at is not None
    return row.removed


async def remaining(publisher: Publisher, made: EvalWorld) -> list[str]:
    rows = await publisher.world.sql(
        "SELECT question_id FROM test_questions WHERE org_id = :o AND domain_id = :d ORDER BY 1",
        o=made.org.tenant.org_id,
        d=made.org.tenant.domain,
    )
    return [r.question_id for r in rows]


async def test_no_word_of_a_deleted_document_is_left_after_a_run_quoted_it_stubbed(
    reader: Publisher, settings: Settings, db: Database, programs: Stack, ingest: Services
) -> None:
    made = await world_of(reader, [QUOTING, NEAR, TRAVEL])
    run_id = await ran(reader, settings, db, programs, made)
    report = (await run_row(reader, run_id)).report
    assert report is not None

    # The search finds the word before the deletion, so finding nothing afterwards means something.
    before = await everywhere(reader, made, settings)
    assert {"artifact", "parsed", "prompt"} <= set(before.objects)
    assert {"chunks", "test_questions"} <= set(before.rows)

    target = await delete(reader, made)
    assert await run_one(ingest)
    after = await everywhere(reader, made, settings)
    assert (after.objects, after.rows) == ([], {})

    counted = await removed(reader, target)
    assert (counted["test_questions"], counted["test_set_copies"]) == (1, 1)
    # The near miss goes, its question stays, and so does every question about something else.
    assert await remaining(reader, made) == ["q-002", "q-009"]
    # The report stays. The questions it listed are gone from the list, and nothing else.
    row = await run_row(reader, run_id)
    assert row.report["rows"] == report["rows"]
    owner = await reader.api.headers(made.org.user("domain_owner"))
    listed = await reader.api.call("GET", f"{made.base}/runs/{run_id}/questions", owner)
    assert listed.status_code == 200, listed.text
    assert sorted(i["question_id"] for i in listed.json()["items"]) == ["q-002", "q-009"]
    # The ID it was uploaded as is given up only now.
    assert (
        await reader.world.scalar("SELECT external_id FROM documents WHERE document_id = :d", d=target)
        == f"deleted-{target}"
    )


async def test_a_quoting_question_is_cleared_from_traces_that_never_had_the_document_stubbed(
    reader: Publisher, settings: Settings, db: Database, programs: Stack, ingest: Services
) -> None:
    made = await world_of(reader, [HIDDEN, TRAVEL])
    run_id = await ran(reader, settings, db, programs, made)
    [asked] = await reader.world.sql(
        "SELECT count(*) AS n, count(*) FILTER (WHERE jsonb_path_exists(record, "
        "'$.passages[*] ? (@.prompt_position != null)')) AS prompted "
        "FROM traces WHERE run_id = :r AND question_id = 'q-003'",
        r=run_id,
    )
    assert (asked.n, asked.prompted) == (2, 0)
    assert "artifact" in (await everywhere(reader, made, settings)).objects

    target = await delete(reader, made)
    assert await run_one(ingest)
    after = await everywhere(reader, made, settings)
    assert (after.objects, after.rows) == ([], {})
    assert (await removed(reader, target))["traces_scrubbed"] >= 2


async def test_a_purge_waits_for_a_record_that_is_being_stored_stubbed(
    reader: Publisher, settings: Settings, db: Database, programs: Stack, ingest: Services
) -> None:
    made = await world_of(reader, [QUOTING, TRAVEL])
    await ran(reader, settings, db, programs, made)
    target = await delete(reader, made)
    engine = create_async_engine(settings.owner_url(), poolclass=NullPool)
    try:
        async with engine.connect() as gateway:
            # As the gateway does it: checked before the deletion, stored after it.
            await gateway.execute(
                text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:k, 0))"),
                {"k": f"traces:{made.org.tenant.org_id}"},
            )
            purge = asyncio.create_task(run_one(ingest))
            await asyncio.sleep(3)
            assert not purge.done(), "it did not wait"
            late = uuid7()
            await gateway.execute(
                text(
                    "INSERT INTO traces SELECT (jsonb_populate_record(t, jsonb_build_object('trace_id', CAST(:new AS text)))).* "
                    "FROM traces t WHERE t.org_id = :o AND t.documents @> ARRAY[CAST(:d AS uuid)] LIMIT 1"
                ),
                {"new": str(late), "o": made.org.tenant.org_id, "d": target},
            )
            await gateway.commit()
            assert await purge
    finally:
        await engine.dispose()
    record = await reader.world.scalar("SELECT record FROM traces WHERE trace_id = :t", t=late)
    assert record["amended"][-1]["reason"] == "document_deleted"
    after = await everywhere(reader, made, settings)
    assert (after.objects, after.rows) == ([], {})


async def test_a_run_whose_questions_were_deleted_cannot_be_continued_stubbed(
    reader: Publisher, settings: Settings, db: Database, programs: Stack, ingest: Services
) -> None:
    made = await world_of(reader, [QUOTING, TRAVEL])
    run_id = await start(reader, settings, db, made)
    # Stopped before it asked anything, so there is something left to continue.
    owner = await reader.api.headers(made.org.user("domain_owner"))
    stopped = await reader.api.call("POST", f"{made.base}/runs/{run_id}/stop", owner, {})
    assert stopped.status_code < 300, stopped.text
    await work_one(db, settings, programs.gateway)
    await reader.world.sql(
        "UPDATE eval_runs SET record = record - 'incomplete_reason' WHERE run_id = :r RETURNING 1", r=run_id
    )
    await delete(reader, made)
    assert await run_one(ingest)
    refused = await continue_it(reader, made, run_id)
    assert refused.status_code == 409, refused.text
    assert QUOTES_DELETED in refused.text


async def test_a_run_waiting_when_the_purge_ran_ends_saying_why_and_asks_nothing_stubbed(
    reader: Publisher, settings: Settings, db: Database, programs: Stack, ingest: Services
) -> None:
    made = await world_of(reader, [QUOTING, TRAVEL])
    run_id = await start(reader, settings, db, made)
    await delete(reader, made)
    assert await run_one(ingest)
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert (row.state, row.record["incomplete_reason"]) == ("incomplete", QUOTES_DELETED)
    assert await reader.world.scalar("SELECT count(*) FROM traces WHERE run_id = :r", r=run_id) == 0
    assert (await everywhere(reader, made, settings)).objects == []


async def test_a_run_stops_asking_from_the_moment_of_deletion_stubbed(
    reader: Publisher, settings: Settings, db: Database, programs: Stack, ingest: Services
) -> None:
    """Deleted and not yet purged: asking would write the words the purge is about to remove."""
    made = await world_of(reader, [QUOTING])
    run_id = await start(reader, settings, db, made)
    await delete(reader, made)
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert (row.state, row.record["incomplete_reason"]) == ("incomplete", QUOTES_DELETED)
    assert await reader.world.scalar("SELECT count(*) FROM traces WHERE run_id = :r", r=run_id) == 0
    assert await run_one(ingest)
    assert (await everywhere(reader, made, settings)).rows == {}


async def test_a_run_started_while_a_purge_removes_its_questions_keeps_no_copy_stubbed(
    reader: Publisher,
    settings: Settings,
    db: Database,
    programs: Stack,
    ingest: Services,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = await world_of(reader, [QUOTING, TRAVEL])
    await delete(reader, made)
    drafted = service._draft

    async def then_purge(*args: Any) -> Any:
        draft = await drafted(*args)
        assert await run_one(ingest)  # the questions go between reading them and keeping the copy
        return draft

    monkeypatch.setattr(service, "_draft", then_purge)
    with pytest.raises(service.CannotStart) as refused:
        await start(reader, settings, db, made)
    assert "changed while the run" in refused.value.message
    assert (await everywhere(reader, made, settings)).objects == []


async def other_domain(publisher: Publisher, made: EvalWorld, run_id: UUID, *, holds: str) -> UUID:
    """A second domain of the organisation whose run kept the same bytes. `holds` says which of
    the questions it still has."""
    org, mine, domain = made.org.tenant.org_id, made.org.tenant.domain, uuid7()
    world = publisher.world
    await world.sql(
        "INSERT INTO domains (org_id, domain_id, name, slug) VALUES (:o, :d, 'Second', 'second') RETURNING 1",
        o=org,
        d=domain,
    )
    await world.sql(
        "INSERT INTO test_questions (org_id, domain_id, question_id, set_name, unit_id, body, origin) "  # noqa: S608
        f"SELECT org_id, :new, question_id, set_name, unit_id, body, origin FROM test_questions "
        f"WHERE org_id = :o AND domain_id = :d AND {holds} RETURNING 1",
        new=domain,
        o=org,
        d=mine,
    )
    await world.sql(
        "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, test_set, test_set_version, record) "
        "SELECT org_id, :new_run, :new, kind, state, test_set, test_set_version, record FROM eval_runs "
        "WHERE run_id = :r RETURNING 1",
        new_run=uuid7(),
        new=domain,
        r=run_id,
    )
    return domain


@pytest.mark.parametrize(("holds", "kept"), [("true", True), ("question_id <> 'q-009'", False)])
async def test_a_copy_another_domain_still_needs_is_that_domains_stubbed(
    holds: str,
    kept: bool,
    reader: Publisher,
    settings: Settings,
    db: Database,
    programs: Stack,
    ingest: Services,
) -> None:
    made = await world_of(reader, [QUOTING, TRAVEL])
    run_id = await ran(reader, settings, db, programs, made)
    await other_domain(reader, made, run_id, holds=holds)
    version = (await run_row(reader, run_id)).record["test_set_version"]
    target = await delete(reader, made)
    assert await run_one(ingest)
    assert (await removed(reader, target))["test_set_copies"] == (0 if kept else 1)
    store = ObjectStore(settings)
    key = f"org/{made.org.tenant.org_id}/artifact/{version}"
    listed = store.client.list_objects_v2(Bucket=store.bucket, Prefix=key).get("Contents", [])
    assert bool(listed) is kept
    # Either way this domain's run is over: its questions are gone.
    await reader.world.sql(
        "UPDATE eval_runs SET state = 'incomplete' WHERE run_id = :r RETURNING 1", r=run_id
    )
    refused = await continue_it(reader, made, run_id)
    assert refused.status_code == 409, refused.text
    assert QUOTES_DELETED in refused.text


async def test_a_purge_that_cannot_remove_a_copy_is_not_finished_stubbed(
    reader: Publisher,
    settings: Settings,
    db: Database,
    programs: Stack,
    ingest: Services,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = await world_of(reader, [QUOTING])
    run_id = await ran(reader, settings, db, programs, made)
    version = (await run_row(reader, run_id)).record["test_set_version"]
    real = OrgFiles.delete

    async def keep_the_copy(files: OrgFiles, key: str) -> None:
        if not key.endswith(version):
            await real(files, key)  # the store says yes to this one too, and keeps the file

    monkeypatch.setattr(OrgFiles, "delete", keep_the_copy)
    target = await delete(reader, made)
    assert await run_one(ingest)
    [row] = await reader.world.sql("SELECT purged_at FROM tombstones WHERE document_id = :d", d=target)
    assert row.purged_at is None
    assert await remaining(reader, made) == ["q-001"]  # still what says which copy to remove
    said = await reader.world.scalar(
        "SELECT error FROM jobs WHERE org_id = :o AND kind = 'document.purge'", o=made.org.tenant.org_id
    )
    assert said == "left_test_set_copies"


@pytest.mark.parametrize(
    "point", ["purge:passages", "purge:traces", "purge:tests", "purge:copies-deleted", "purge:check"]
)
async def test_a_purge_killed_at_any_step_still_removes_the_questions_and_copies_stubbed(
    point: str,
    reader: Publisher,
    settings: Settings,
    db: Database,
    programs: Stack,
    stub_models: StubModels,
    tmp_path: Path,
) -> None:
    made = await world_of(reader, [QUOTING, NEAR, TRAVEL])
    await ran(reader, settings, db, programs, made)
    # The killed program takes the oldest job there is, so nothing else may be waiting.
    await reader.world.sql("DELETE FROM jobs WHERE state IN ('queued', 'running') RETURNING 1")
    target = await delete(reader, made)
    await crash_then_finish(settings, stub_models, point, tmp_path / "sent", "document.purge", reader.world)
    counted = await removed(reader, target)
    assert (counted["test_questions"], counted["test_set_copies"]) == (1, 1)
    after = await everywhere(reader, made, settings)
    assert (after.objects, after.rows) == ([], {})


def test_a_copy_is_found_by_question_by_evidence_and_by_near_miss() -> None:
    body = {"question_id": "a", "evidence": [{"doc_id": "D"}], "near_miss": None}
    assert quotes([body], {"a"}, "other")
    assert quotes([body], set(), "D")
    assert quotes([{**body, "evidence": [], "near_miss": {"doc_id": "D"}}], set(), "D")
    assert not quotes([body], {"b"}, "other")
