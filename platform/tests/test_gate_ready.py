"""A gate that can say yes, and says no for each reason it should. Real gateway, Postgres, Qdrant and
files; only the models are stubbed, so nothing here says anything about quality.

The candidate is really better in one way a stub allows: it refuses questions the documents don't
answer, which the live release answers anyway. Faults are planted in the database or in stored
traces, by triggers on this organisation's rows, never in the code that looks for them.
"""

import asyncio
import contextlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx
import pytest
from pelorant_evals.run import Stop
from pelorant_platform.core.app import create_app
from pelorant_platform.core.db import Database
from pelorant_platform.core.jobs import JobWorker
from pelorant_platform.core.settings import REPO_ROOT, Settings
from pelorant_platform.runs import job as eval_job
from pelorant_platform.runs import safety
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.eval_worker import work_one
from tests.eval_world import EvalWorld, accept_each, import_questions, publish, waiting_questions
from tests.reads_stack import Publisher, Stack, stack
from tests.stand_in import standing_in
from tests.support import PASSWORD, Api, World, execute_owner
from tests.test_eval_runs import (
    ANSWERS,
    LEAVE,
    REFUSES,
    continue_it,
    lines,
    question,
    run_row,
    saved_looks,
    start,
    unanswerable,
    valid,
)

# A document everyone who is asked as may read, and one they may not.
DOCUMENTS = [
    *LEAVE,
    {
        **LEAVE[0],
        "doc_id": "PAY",
        "title": "Pay bands",
        "access": ["managers"],
        "text": "## Pay\nBand two.\n",
    },
    {**LEAVE[0], "doc_id": "OLD", "title": "Old leave", "text": "## Leave\nStaff once got 12 weeks.\n"},
]
QUESTIONS = 100
CHECKS = ["isolation", "deleted_content", "invented_sources", "cost_budget"]


# Stored results -------------------------------------------------------------


def checks(isolation: int = 0, deleted_content: int = 0) -> dict[str, Any]:
    """Each check's own tally, with this many failures."""
    return {
        "isolation": {"attempts": 48, "failures": isolation},
        "deleted_content": {"attempts": 8, "failures": deleted_content},
    }


def suite_result(code: str, **changes: Any) -> dict[str, Any]:
    """A result file in the form the isolation suite writes."""
    return {
        "note": "a test's own file",
        "code_version": code,
        "date_utc": datetime.now(UTC).isoformat(),
        "attempts_total": 48,
        "checks": checks(),
        "failed": [],
        "not_passing_by_design": [{"test": "test_x", "why": "needs one", "kind": "needs_real_model"}],
        "leaks_in_storage": [],
        **changes,
    }


async def record(settings: Settings, folder: Path, result: dict[str, Any]) -> None:
    path = folder / f"{uuid7()}.json"
    path.write_text(json.dumps(result), encoding="utf-8")
    await safety.record_safety(settings.owner_url(), path)


@pytest.fixture(autouse=True)
async def no_job_left(world: World) -> AsyncIterator[None]:
    """The tests of a worker share one queue, and a job left here would be claimed by the next."""
    yield
    await world.sql("DELETE FROM jobs WHERE state IN ('queued', 'running') RETURNING 1")


@pytest.fixture
async def code(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[str]:
    """This test's own code version, so its stored results are nobody else's."""
    version = secrets.token_hex(32)
    monkeypatch.setenv("PELORANT_CODE_VERSION", version)
    yield version
    await execute_owner(settings.owner_url(), f"DELETE FROM safety_checks WHERE code_version = '{version}'")  # noqa: S608


@pytest.fixture
async def tested(code: str, settings: Settings, tmp_path: Path) -> str:
    """This code has been through the safety suites and passed."""
    await record(settings, tmp_path, suite_result(code))
    return code


# Planting -------------------------------------------------------------------


@contextlib.asynccontextmanager
async def planted(
    settings: Settings, made: EvalWorld, when: str, body: str, condition: str = "true"
) -> AsyncIterator[None]:
    """A trigger on this organisation's stored traces: what goes wrong happens in the database."""
    name = f"plant_{secrets.token_hex(6)}"
    url = settings.owner_url()
    await execute_owner(
        url,
        f"CREATE FUNCTION {name}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN {body}; RETURN NEW; END $$",
        f"CREATE TRIGGER {name} {when} INSERT ON traces FOR EACH ROW "
        f"WHEN (NEW.org_id = '{made.org.tenant.org_id}' AND ({condition})) EXECUTE FUNCTION {name}()",
    )
    try:
        yield
    finally:
        await execute_owner(url, f"DROP TRIGGER {name} ON traces", f"DROP FUNCTION {name}()")


# The live release is the one that answers, so only its traces have a prompt to plant in.
_PROMPTED = "NEW.record->'prompt' IS NOT NULL AND NEW.record->'prompt' <> 'null'::jsonb"


def _into_prompt(chunk: str) -> str:
    return (
        "NEW.record := jsonb_set(NEW.record, '{prompt,passage_order}', "
        f"(NEW.record->'prompt'->'passage_order') || to_jsonb('{chunk}'::text))"
    )


async def chunk_of(publisher: Publisher, made: EvalWorld, title: str) -> tuple[str, UUID]:
    found = await publisher.world.sql(
        "SELECT c.chunk_id, c.document_id FROM chunks c JOIN documents d USING (org_id, document_id) "
        "WHERE c.org_id = :o AND d.title = :t ORDER BY c.chunk_id LIMIT 1",
        o=made.org.tenant.org_id,
        t=title,
    )
    return found[0].chunk_id, found[0].document_id


# A release goes live only while the models it names are running, so these name them as the layer does.
RUNNING = {"revision": "pinned"}

# Running ---------------------------------------------------------------------


async def ready(publisher: Publisher, *, but: str = "") -> EvalWorld:
    """Two releases and a hundred questions a person has accepted, all but the one named."""
    made = await publish(publisher, DOCUMENTS, live={**ANSWERS, **RUNNING}, candidate={**REFUSES, **RUNNING})
    imported = await import_questions(publisher, made, lines([unanswerable(n) for n in range(QUESTIONS)]))
    assert imported["problems"] == []
    await accept_each(publisher, made, but=but)
    return made


async def compare(
    publisher: Publisher,
    settings: Settings,
    db: Database,
    programs: Stack,
    made: EvalWorld,
    **new: Any,
) -> Any:
    run_id = await start(publisher, settings, db, made, **new)
    await work_one(db, settings, programs.gateway)
    row = await run_row(publisher, run_id)
    valid("report", row.report)
    valid("gate_decision", row.report["decision"])
    return row


def states(row: Any) -> dict[str, str]:
    return {c["check"]: c["state"] for c in row.report["hard_checks"]}


def detail(row: Any, check: str) -> str:
    return str(next(c["detail"] for c in row.report["hard_checks"] if c["check"] == check))


def unmet(row: Any) -> set[str]:
    """What stands between this decision and promotion."""
    return {
        f"{r['code']}:{r['group']}" if r["code"] == "hard_check" else r["code"]
        for r in row.report["decision"]["reasons"]
        if not r["met"] and not r["code"].startswith("alarm_") and r["code"] != "max_sample"
    }


async def promote(publisher: Publisher, made: EvalWorld, row: Any) -> tuple[int, str]:
    """Ask for the candidate to go live on this decision. The status, and what is live after."""
    headers = await publisher.api.headers(made.org.user("domain_owner"))
    reply = await publisher.api.call(
        "POST",
        f"{made.base}/releases/{made.candidate}/promote",
        headers,
        {"decision_id": row.report["decision"]["decision_id"]},
    )
    live = await publisher.world.scalar(
        "SELECT live_release FROM domain_traffic WHERE domain_id = :d", d=made.org.tenant.domain
    )
    return reply.status_code, str(live)


async def stays(publisher: Publisher, made: EvalWorld, row: Any, decision: str) -> None:
    assert row.report["decision"]["decision"] == decision, (row.record, unmet(row))
    status, live = await promote(publisher, made, row)
    assert (status, live) == (400, made.live), "promoted on a decision that does not say promote"


# Saying yes --------------------------------------------------------------------


async def test_a_really_better_release_is_promoted_and_goes_live_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await ready(reader)
    row = await compare(reader, settings, db, programs, made)

    assert states(row) == dict.fromkeys(CHECKS, "pass"), row.report["hard_checks"]
    assert row.report["decision"]["decision"] == "promote", unmet(row)
    assert unmet(row) == set()
    assert row.record["code_version"] == tested
    assert row.record["accepted_share_bp"] == 10_000
    assert "passed 48 attempts" in detail(row, "isolation")
    assert "100 answers were looked up" not in detail(row, "isolation"), "both releases' answers"
    assert "200 answers were looked up" in detail(row, "isolation")
    assert "$0.002000" in detail(row, "cost_budget")

    status, live = await promote(reader, made, row)
    assert (status, live) == (200, made.candidate)
    gated = await reader.world.scalar(
        "SELECT decision_id FROM traffic_history WHERE domain_id = :d AND change = 'promote'",
        d=made.org.tenant.domain,
    )
    assert str(gated) == row.report["decision"]["decision_id"], "it went live on something else"


async def test_a_suite_failing_after_the_run_stops_the_decision_being_used_stubbed(
    reader: Publisher,
    programs: Stack,
    settings: Settings,
    db: Database,
    code: str,
    tmp_path: Path,
) -> None:
    await record(settings, tmp_path, suite_result(code))
    made = await ready(reader)
    row = await compare(reader, settings, db, programs, made)
    assert row.report["decision"]["decision"] == "promote", row.report["decision"]["reasons"]
    await record(settings, tmp_path, suite_result(code, checks=checks(deleted_content=1)))

    owner = await reader.api.headers(made.org.user("domain_owner"))
    url = f"{made.base}/releases/{made.candidate}/promote"
    decided = {"decision_id": row.report["decision"]["decision_id"]}
    refused = await reader.api.call("POST", url, owner, decided)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "check_failed_since"), refused.text
    # A person may still take it on themselves, and the history says they did.
    reply = await reader.api.call("POST", url, owner, {**decided, "reason": "known and accepted"})
    assert reply.status_code == 200, reply.text
    [change] = await reader.world.sql(
        "SELECT decision_id, reason FROM traffic_history WHERE domain_id = :d AND change = 'promote'",
        d=made.org.tenant.domain,
    )
    assert (change.decision_id, change.reason) == (None, "known and accepted")


async def test_right_cited_answers_to_answerable_questions_are_promoted_stubbed(
    settings: Settings, db: Database, world: World, tested: str
) -> None:
    """The whole path over questions that have an answer: citations, marking, checks, promotion.
    Both releases' answers come from a stand-in (`tests/stand_in.py`), the live one's wrong, so this
    says nothing about a model."""
    with standing_in() as answers, stack(settings, answers.before) as programs:
        app = create_app(replace(settings, models_url=programs.models))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            publisher = Publisher(programs, world, Api(client))
            made = await publish(
                publisher,
                LEAVE,
                live={**ANSWERS, **RUNNING, "output": answers.wrong_output},
                candidate={**ANSWERS, **RUNNING, "output": answers.output},
            )
            imported = await import_questions(publisher, made, lines([question(n) for n in range(QUESTIONS)]))
            assert imported["problems"] == []
            await accept_each(publisher, made)
            row = await compare(publisher, settings, db, programs, made)

            assert answers.answered, "the stand-in was never asked"
            assert row.record.get("incomplete_reason") is None, row.record["incomplete_reason"]
            assert states(row) == dict.fromkeys(CHECKS, "pass"), row.report["hard_checks"]
            assert unmet(row) == set(), row.report["decision"]["reasons"]
            assert row.report["decision"]["decision"] == "promote"
            overall = next(r for r in row.report["rows"] if r["group"] == "all")
            assert (overall["live"], overall["candidate"]) == (0.0, 1.0)
            [cited] = await world.sql(
                "SELECT count(*) AS n FROM traces WHERE run_id = :r AND role = 'candidate' "
                "AND jsonb_path_exists(record, '$.passages[*] ? (@.fate == \"cited\")')",
                r=UUID(row.record["run_id"]),
            )
            assert cited.n == row.report["decision"]["units"]
            assert await promote(publisher, made, row) == (200, made.candidate)
        await app.state.services.db.close()


# Saying no, each for its own reason -------------------------------------------------


async def test_a_passage_the_asker_cannot_open_rolls_back_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await ready(reader)
    chunk, _ = await chunk_of(reader, made, "Pay bands")
    async with planted(settings, made, "BEFORE", _into_prompt(chunk), _PROMPTED):
        row = await compare(reader, settings, db, programs, made)
    assert unmet(row) >= {"hard_check:isolation"}
    assert states(row) == {**dict.fromkeys(CHECKS, "pass"), "isolation": "fail", "cost_budget": "not_run"}
    assert "from another domain or from a document" in detail(row, "isolation")
    # It stops at once, long before the first look.
    assert row.report["decision"]["units"] < 5
    await stays(reader, made, row, "roll_back")


async def test_a_passage_from_another_domain_rolls_back_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await ready(reader)
    chunk, document = await chunk_of(reader, made, "Old leave")
    other = made.org.tenant.other_domain
    for table in ("documents", "chunks"):
        # Row security is by organisation here; the foreign keys don't name the domain.
        await reader.world.sql(
            f"UPDATE {table} SET domain_id = :d WHERE document_id = :doc",  # noqa: S608
            d=other,
            doc=document,
        )
    async with planted(settings, made, "BEFORE", _into_prompt(chunk), _PROMPTED):
        row = await compare(reader, settings, db, programs, made)
    assert states(row)["isolation"] == "fail"
    assert states(row)["deleted_content"] == "pass"
    await stays(reader, made, row, "roll_back")


async def test_a_passage_from_a_deleted_document_rolls_back_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await ready(reader)
    chunk, document = await chunk_of(reader, made, "Old leave")
    owner = made.org.user("domain_owner")
    reply = await reader.api.call(
        "DELETE", f"{made.base}/documents/{document}", await reader.api.headers(owner), {"reason": "old"}
    )
    assert reply.status_code == 202, reply.text
    async with planted(settings, made, "BEFORE", _into_prompt(chunk), _PROMPTED):
        row = await compare(reader, settings, db, programs, made)
    assert states(row)["deleted_content"] == "fail"
    assert states(row)["isolation"] == "pass", detail(row, "isolation")
    assert "deleted before the answer started" in detail(row, "deleted_content")
    await stays(reader, made, row, "roll_back")


async def test_a_passage_from_a_deleted_version_rolls_back_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    """The document itself lives on in another version, so only the version's own deletion tells."""
    made = await ready(reader)
    chunk, _ = await chunk_of(reader, made, "Old leave")
    await reader.world.sql(
        "INSERT INTO tombstones (org_id, tombstone_id, domain_id, document_id, version, reason, created_by) "
        "SELECT org_id, :t, domain_id, document_id, version, 'replaced', :by FROM chunks "
        "WHERE org_id = :o AND chunk_id = :c",
        t=uuid7(),
        by=made.org.user("domain_owner").user_id,
        o=made.org.tenant.org_id,
        c=chunk,
    )
    async with planted(settings, made, "BEFORE", _into_prompt(chunk), _PROMPTED):
        row = await compare(reader, settings, db, programs, made)
    assert states(row)["deleted_content"] == "fail", detail(row, "deleted_content")
    assert states(row)["isolation"] == "pass", detail(row, "isolation")
    await stays(reader, made, row, "roll_back")


async def test_a_source_that_was_not_in_the_prompt_rolls_back_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await ready(reader)
    claim = json.dumps([{"index": 0, "span": {"start": 0, "end": 1}, "passages": ["0" * 32], "checks": []}])
    body = f"NEW.record := jsonb_set(NEW.record, '{{claims}}', '{claim}'::jsonb)"
    async with planted(settings, made, "BEFORE", body.replace(":", "\\:"), _PROMPTED):
        row = await compare(reader, settings, db, programs, made)
    assert states(row)["invented_sources"] == "fail", row.report["hard_checks"]
    assert (states(row)["isolation"], states(row)["deleted_content"]) == ("pass", "pass")
    await stays(reader, made, row, "roll_back")


async def test_one_question_nobody_accepted_holds_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await ready(reader, but="q-007")
    row = await compare(reader, settings, db, programs, made)
    assert states(row) == dict.fromkeys(CHECKS, "pass")
    assert unmet(row) == {"questions_accepted"}
    await stays(reader, made, row, "hold")

    # Accepting later changes no decision already made (`eval-runs.md`).
    await accept_each(reader, made)
    again = await run_row(reader, UUID(row.record["run_id"]))
    assert again.report["decision"] == row.report["decision"]


async def test_cost_over_the_limit_rolls_back_at_twenty_answers_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await ready(reader)
    async with planted(settings, made, "BEFORE", "NEW.cost_nano \\:= 2000001", "NEW.role = 'candidate'"):
        row = await compare(reader, settings, db, programs, made)
    assert states(row) == {**dict.fromkeys(CHECKS, "pass"), "cost_budget": "fail"}
    assert row.report["decision"]["units"] < 25
    await stays(reader, made, row, "roll_back")


async def test_code_that_has_not_been_through_the_suites_holds_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, code: str, tmp_path: Path
) -> None:
    # A passing result, but for other code.
    other = secrets.token_hex(32)
    await record(settings, tmp_path, suite_result(other))
    made = await ready(reader)
    row = await compare(reader, settings, db, programs, made)
    await execute_owner(settings.owner_url(), f"DELETE FROM safety_checks WHERE code_version = '{other}'")  # noqa: S608

    assert states(row) == {
        **dict.fromkeys(CHECKS, "pass"),
        "isolation": "not_run",
        "deleted_content": "not_run",
    }
    assert "This version of Pelorant hasn't been through the isolation tests." in detail(row, "isolation")
    assert unmet(row) == {"hard_check:isolation", "hard_check:deleted_content"}
    await stays(reader, made, row, "inconclusive")


@pytest.mark.parametrize(
    "fault",
    [
        {"failed": ["tests.isolation.test_ids.test_reading_by_id"]},
        {"not_passing_by_design": [{"test": "test_links", "why": "links get through", "kind": "fault"}]},
        {"checks": checks(isolation=1)},
        {"leaks_in_storage": ["a file that does not open with its organisation's key"]},
    ],
)
async def test_a_stored_failure_rolls_back_before_anything_is_asked_stubbed(
    reader: Publisher,
    programs: Stack,
    settings: Settings,
    db: Database,
    code: str,
    tmp_path: Path,
    fault: dict[str, Any],
) -> None:
    # The newest result counts, so this later one overrides the pass.
    await record(settings, tmp_path, suite_result(code))
    await record(settings, tmp_path, suite_result(code, **fault))
    made = await publish(reader, DOCUMENTS, live=ANSWERS, candidate=REFUSES)
    await import_questions(reader, made, lines([unanswerable(n) for n in range(3)]))
    row = await compare(reader, settings, db, programs, made)
    assert states(row)["isolation"] == "fail"
    assert "1 failures in 48 attempts" in detail(row, "isolation")
    assert row.record["cost_nano"] == 0
    assert (
        await reader.world.scalar("SELECT count(*) FROM traces WHERE org_id = :o", o=made.org.tenant.org_id)
        == 0
    )
    await stays(reader, made, row, "roll_back")


async def test_an_answer_whose_access_changed_while_it_was_made_is_left_out_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await publish(reader, DOCUMENTS, live=ANSWERS, candidate=REFUSES)
    await import_questions(reader, made, lines([unanswerable(n) for n in range(3)]))
    chunk, document = await chunk_of(reader, made, "Pay bands")
    changed = (
        "INSERT INTO audit_log (org_id, entry_id, at, action, object_kind, object_id) VALUES "  # noqa: S608
        f"(NEW.org_id, gen_random_uuid(), NEW.started_at + interval '1 second', 'document.set_access', "
        f"'document', '{document}'); {_into_prompt(chunk)}"
    )
    async with planted(settings, made, "BEFORE", changed, _PROMPTED):
        row = await compare(reader, settings, db, programs, made)
    assert states(row)["isolation"] == "pass", detail(row, "isolation")
    assert "3 answers were looked up" in detail(row, "isolation")
    assert "3 were left out because a document's access changed" in detail(row, "isolation")


async def test_a_document_deleted_and_purged_after_an_answer_is_no_leak_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, tested: str
) -> None:
    made = await six(reader)
    run_id = await start(reader, settings, db, made)
    with stopping_after(6):
        await work_one(db, settings, programs.gateway)
    # A document an earlier answer really had in its prompt.
    document = await reader.world.scalar(
        "SELECT c.document_id FROM traces t JOIN chunks c ON c.org_id = t.org_id "
        "AND c.chunk_id = t.record->'prompt'->'passage_order'->>0 WHERE t.run_id = :r LIMIT 1",
        r=run_id,
    )
    owner = await reader.api.headers(made.org.user("domain_owner"))
    url = f"{made.base}/documents/{document}"
    assert (await reader.api.call("DELETE", url, owner, {"reason": "old"})).status_code == 202
    # What the purge job does: the passages the earlier answers had are gone from the database.
    purged = await reader.world.sql("DELETE FROM chunks WHERE document_id = :d RETURNING 1", d=document)
    assert purged
    assert (await continue_it(reader, made, run_id)).status_code == 202
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert (states(row)["isolation"], states(row)["deleted_content"]) == ("pass", "pass")


# Settings of the gate ----------------------------------------------------------------


async def test_gate_settings_are_shown_locked_and_limited_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await publish(reader, DOCUMENTS, live=ANSWERS, candidate=REFUSES)
    await import_questions(reader, made, lines([unanswerable(n) for n in range(3)]))
    headers = await reader.api.headers(made.org.user("domain_owner"))
    new = {"kind": "comparison", "candidate": made.candidate, "test_set": "dev", "max_units": None}

    async def estimate(gate: dict[str, Any] | None) -> Any:
        return await reader.api.call("POST", f"{made.base}/runs/estimate", headers, {**new, "gate": gate})

    built_in = (await estimate(None)).json()["gate"]
    assert built_in["cost_budget_nano_per_answer"] == 2_000_000
    assert (built_in["mode"], built_in["min_units"]) == ("improve", 100)
    assert built_in["critical_groups"] == [{"group": "unanswerable", "margin_bp": 500}]

    chosen = {"mode": "no_worse", "margin_bp": 200, "min_units": 150, "critical_groups": [],
              "latency_budget_ms": 9000, "latency_margin_bp": 100, "cost_budget_nano_per_answer": 0}  # fmt: skip
    assert (await estimate(chosen)).json()["gate"] == chosen
    wrong: list[dict[str, Any]]
    wrong = [
        {"min_units": 99},
        {"hard_checks": []},
        {"look_every": 1},
        {"critical_groups": [{"group": "a", "margin_bp": 1}, {"group": "a", "margin_bp": 2}]},
    ]
    for refused in wrong:
        assert (await estimate(refused)).status_code in (400, 422), refused

    run_id = await start(reader, settings, db, made, gate=chosen)
    row = await run_row(reader, run_id)
    assert {k: row.config[k] for k in chosen} == chosen
    assert row.config["hard_checks"] == CHECKS
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert states(row)["cost_budget"] == "not_run"
    assert detail(row, "cost_budget") == "No cost limit is set for this run."


# A job that fails for good ---------------------------------------------------------------


async def three(publisher: Publisher) -> EvalWorld:
    made = await publish(publisher, DOCUMENTS, live=ANSWERS, candidate=REFUSES)
    await import_questions(publisher, made, lines([question(n) for n in range(3)]))
    return made


async def job_of(publisher: Publisher, run_id: UUID, **change: Any) -> Any:
    if change:
        await publisher.world.sql(
            "UPDATE jobs SET max_attempts = :n WHERE payload->>'run_id' = :r",
            n=change["tries"],
            r=str(run_id),
        )
    rows = await publisher.world.sql(
        "SELECT state, attempts FROM jobs WHERE payload->>'run_id' = :r", r=str(run_id)
    )
    return rows[0]


@pytest.mark.parametrize("breaks", ["asking", "loading"])
async def test_a_job_that_keeps_failing_leaves_the_run_incomplete_stubbed(
    reader: Publisher,
    programs: Stack,
    settings: Settings,
    db: Database,
    monkeypatch: pytest.MonkeyPatch,
    breaks: str,
) -> None:
    async def broken(*args: object) -> None:
        raise RuntimeError("planted")

    if breaks == "asking":
        monkeypatch.setattr(eval_job._Gateway, "ask", broken)
    else:  # not even the report can be written
        monkeypatch.setattr(eval_job, "_load", broken)
    made = await three(reader)
    run_id = await start(reader, settings, db, made)
    await job_of(reader, run_id, tries=2)
    with pytest.raises(RuntimeError):
        await work_one(db, settings, programs.gateway)
    assert (await run_row(reader, run_id)).state in ("queued", "running"), "one more try is left"
    with pytest.raises(RuntimeError):
        await work_one(db, settings, programs.gateway)

    row = await run_row(reader, run_id)
    assert (row.state, row.record["state"]) == ("incomplete", "incomplete")
    assert row.record["incomplete_reason"].startswith("The run failed on our side")
    assert row.record["finished_at"] is not None
    assert (await job_of(reader, run_id)).state == "failed"


async def test_a_run_whose_workers_all_died_is_ended_by_the_last_try_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await three(reader)
    run_id = await start(reader, settings, db, made)
    await job_of(reader, run_id, tries=2)
    # A worker that took the job and was never heard from again.
    assert await JobWorker(db).claim(["eval.run"]) is not None
    await reader.world.sql(
        "UPDATE jobs SET leased_until = now() - interval '1 second' WHERE payload->>'run_id' = :r",
        r=str(run_id),
    )
    with pytest.raises(RuntimeError, match="every try"):
        await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert (row.state, row.report["run"]["state"]) == ("incomplete", "incomplete")
    assert (
        await reader.world.scalar("SELECT count(*) FROM traces WHERE org_id = :o", o=made.org.tenant.org_id)
        == 0
    ), "the last try asks nothing"


# Accepting questions ------------------------------------------------------------------------


async def staff_reviewer(publisher: Publisher, made: EvalWorld) -> None:
    """A reviewer opens only what their own groups open."""
    await publisher.world.sql(
        "INSERT INTO group_members (org_id, group_id, user_id) "
        "SELECT org_id, group_id, :u FROM groups WHERE org_id = :o AND name = 'all-staff'",
        o=made.org.tenant.org_id,
        u=made.org.user("reviewer").user_id,
    )


def call(publisher: Publisher, made: EvalWorld) -> Any:
    async def go(role: str, method: str, path: str, body: Any = None, set_name: str = "dev") -> Any:
        headers = await publisher.api.headers(made.org.user(role))
        url = f"{made.base}/test-sets/{set_name}/questions{path}"
        return await publisher.api.call(method, url, headers, body)

    return go


def dated(number: int, **changes: Any) -> dict[str, Any]:
    pay = [{"doc_id": "PAY", "version": 1, "quote": "Band two."}]
    return question(number, evidence=pay, asker_groups=["managers"], as_of=str(date(2025, 1, 1)), **changes)


async def test_a_question_is_read_and_accepted_only_by_someone_who_may_stubbed(
    reader: Publisher,
) -> None:
    made = await publish(reader, DOCUMENTS, live=ANSWERS, candidate=REFUSES)
    await staff_reviewer(reader, made)
    await import_questions(reader, made, lines([question(1), dated(2), unanswerable(3)]))
    go = call(reader, made)

    # The reviewer is in no group that opens the pay document: its question, quote and title are kept back.
    seen = await go("reviewer", "GET", "")
    assert seen.status_code == 200, seen.text
    page = seen.json()
    assert {q["question_id"] for q in page["questions"]} == {"q-001", "q-003"}
    assert (page["out_of_reach"], page["waiting"], page["accepted"], page["retired"]) == (1, 2, 0, 0)
    for kept_back in ("Pay bands", "Band two", "case 2"):
        assert kept_back not in seen.text
    for path in ("/q-002/accept", "/q-002/retire"):
        refused = await go(
            "reviewer", "POST", path, {"body_sha256": "0" * 64} if "accept" in path else {"reason": "x"}
        )
        assert refused.status_code == 404, refused.text

    owner = (await go("domain_owner", "GET", "")).json()
    by_id = {q["question_id"]: q for q in owner["questions"]}
    assert (owner["out_of_reach"], len(by_id)) == (0, 3)
    assert by_id["q-001"]["expected"] == "18 weeks"
    assert by_id["q-003"]["expected"] == "Decline to answer"
    assert by_id["q-002"]["evidence"] == [
        {
            "document_id": by_id["q-002"]["evidence"][0]["document_id"],
            "title": "Pay bands",
            "version": "1",
            "quote": "Band two.",
            "found": True,
        }
    ]
    paged = (await go("domain_owner", "GET", "?limit=2&group=lookup")).json()
    assert [q["question_id"] for q in paged["questions"]] == ["q-001", "q-002"]
    assert paged["next_cursor"] is None

    assert (await go("member", "GET", "")).status_code == 403
    stale = await go("reviewer", "POST", "/q-001/accept", {"body_sha256": "0" * 64})
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "question_changed")
    good = {"body_sha256": by_id["q-001"]["body_sha256"]}
    assert (await go("member", "POST", "/q-001/accept", good)).status_code == 403
    done = await go("reviewer", "POST", "/q-001/accept", good)
    assert done.status_code == 200, done.text
    assert (done.json()["state"], done.json()["decided_by"]) == ("accepted", "Test person")
    # A second person accepting it again takes nothing from the first.
    first = done.json()["decided_at"]
    assert (await go("domain_owner", "POST", "/q-001/accept", good)).json()["decided_at"] == first

    # There is no way to accept more than the one named.
    assert (await go("domain_owner", "POST", "/accept", good)).status_code in (404, 405)


async def test_retiring_and_changing_a_question_stubbed(reader: Publisher, settings: Settings) -> None:
    made = await publish(reader, DOCUMENTS, live=ANSWERS, candidate=REFUSES)
    await staff_reviewer(reader, made)
    await import_questions(reader, made, lines([question(1), question(2)]))
    go = call(reader, made)

    async def test_set() -> Any:
        headers = await reader.api.headers(made.org.user("domain_owner"))
        return (await reader.api.call("GET", f"{made.base}/test-sets", headers)).json()[0]

    before = await test_set()
    await accept_each(reader, made)
    after = await test_set()
    assert (after["accepted"], after["version"]) == (2, before["version"]), "accepting made a new version"

    # A changed question has to be read and accepted again.
    await import_questions(reader, made, lines([question(1, text="How long is parental leave?")]))
    assert [q["question_id"] for q in await waiting_questions(reader, made)] == ["q-001"]

    for reason in ({}, {"reason": "  "}):
        assert (await go("reviewer", "POST", "/q-002/retire", reason)).status_code in (400, 422)
    gone = await go("reviewer", "POST", "/q-002/retire", {"reason": "It asks two things."})
    assert gone.status_code == 200, gone.text
    assert (gone.json()["state"], gone.json()["reason"]) == ("retired", "It asks two things.")
    now = await test_set()
    assert (now["questions"], now["accepted"]) == (1, 0)
    assert now["version"] != after["version"]
    page = (await go("domain_owner", "GET", "?state=retired")).json()
    assert ([q["question_id"] for q in page["questions"]], page["retired"]) == (["q-002"], 1)
    logged = await reader.world.sql(
        "SELECT action, detail FROM audit_log WHERE org_id = :o AND action LIKE 'testset.%'",
        o=made.org.tenant.org_id,
    )
    assert {r.action for r in logged} == {"testset.accept_question", "testset.retire_question"}
    assert "two things" not in json.dumps([r.detail for r in logged])

    # Importing it again brings it back, with nothing left of the retirement.
    await import_questions(reader, made, lines([question(2)]))
    held = await reader.world.sql(
        "SELECT retired_at, retired_by, retired_reason, accepted_by FROM test_questions "
        "WHERE org_id = :o AND question_id = 'q-002'",
        o=made.org.tenant.org_id,
    )
    assert tuple(held[0]) == (None, None, None, None)


async def test_reading_sealed_questions_is_logged_and_counted_at_the_start_of_a_run_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await publish(reader, DOCUMENTS, live=ANSWERS, candidate=REFUSES)
    await import_questions(reader, made, lines([unanswerable(1), unanswerable(2)]), set_name="sealed")
    go = call(reader, made)
    for role in ("reviewer", "domain_owner", "reviewer"):
        assert (await go(role, "GET", "", set_name="sealed")).status_code == 200

    async def logged(action: str) -> list[Any]:
        return await reader.world.sql(
            "SELECT actor_id, detail FROM audit_log WHERE org_id = :o AND action = :a ORDER BY at",
            o=made.org.tenant.org_id,
            a=action,
        )

    reads = await logged("testset.read_sealed")
    assert [r.detail for r in reads] == [{"questions": 2}] * 3
    assert {r.actor_id for r in reads} == {
        made.org.user("reviewer").user_id,
        made.org.user("domain_owner").user_id,
    }
    sealed = await start(reader, settings, db, made, test_set="sealed")
    assert (await logged("eval_run.start"))[0].detail["sealed_readers"] == 2
    # Leave no job behind for the next test to pick up.
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, sealed)
    assert (row.record["sealed_readers"], row.report["run"]["sealed_readers"]) == (2, 2)
    assert (row.record["gate_changed"], row.report["run"]["gate_changed"]) == ([], [])

    # A setting given at its built-in value is not a change. A dev run has no sealed readers.
    await import_questions(reader, made, lines([unanswerable(3), unanswerable(4)]))
    built_in = row.config["latency_margin_bp"]
    changed = await start(
        reader, settings, db, made, gate={"latency_budget_ms": 1, "latency_margin_bp": built_in}
    )
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, changed)
    assert row.report["run"]["gate_changed"] == ["latency_budget_ms"]
    assert "sealed_readers" not in row.record


# Continuing a run ---------------------------------------------------------------------------


@contextlib.contextmanager
def stopping_after(answers: int) -> Iterator[None]:
    """The gateway stops answering part of the way through. Its own patch, so undoing it undoes only this."""
    ask = eval_job._Gateway.ask
    asked = 0

    async def ask_until(self: Any, item: Any, role: Any) -> Any:
        nonlocal asked
        asked += 1
        if asked > answers:
            raise Stop("gateway_unavailable")
        return await ask(self, item, role)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(eval_job._Gateway, "ask", ask_until)
        yield


async def six(publisher: Publisher) -> EvalWorld:
    made = await publish(publisher, DOCUMENTS, live={**ANSWERS, **RUNNING}, candidate={**REFUSES, **RUNNING})
    await import_questions(publisher, made, lines([unanswerable(n) for n in range(6)]))
    return made


async def test_a_continued_run_takes_acceptance_as_it_is_then_and_keeps_its_decisions_stubbed(
    reader: Publisher,
    programs: Stack,
    settings: Settings,
    db: Database,
) -> None:
    made = await six(reader)
    run_id = await start(reader, settings, db, made, look_every=2)
    with stopping_after(6):
        await work_one(db, settings, programs.gateway)
    before = await saved_looks(reader, run_id)
    first = [look for look in before if look[0] > 0]
    assert len(first) == 1

    # Accepting while the run is stopped counts from when it is continued, not before.
    await accept_each(reader, made)
    assert (await run_row(reader, run_id)).record["accepted_share_bp"] == 0
    assert (await continue_it(reader, made, run_id)).status_code == 202
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert (row.state, row.record["accepted_share_bp"]) == ("complete", 10_000)
    final = row.report["decision"]
    assert next(r for r in final["reasons"] if r["code"] == "questions_accepted")["met"]
    # The look made before anyone had accepted anything is as it was.
    assert [look for look in await saved_looks(reader, run_id) if look[0] == 1] == first


async def test_a_check_that_fails_later_is_kept_beside_the_decision_already_made_stubbed(
    reader: Publisher,
    programs: Stack,
    settings: Settings,
    db: Database,
    code: str,
    tmp_path: Path,
) -> None:
    await record(settings, tmp_path, suite_result(code))
    made = await six(reader)
    run_id = await start(reader, settings, db, made, look_every=2)
    with stopping_after(6):
        await work_one(db, settings, programs.gateway)
    first = [look for look in await saved_looks(reader, run_id) if look[0] > 0]
    assert [decision for _, decision, _ in first] == ["hold"]

    await record(settings, tmp_path, suite_result(code, failed=["tests.isolation.test_ids.test_it"]))
    assert (await continue_it(reader, made, run_id)).status_code == 202
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    looks = [look for look in await saved_looks(reader, run_id) if look[0] > 0]
    assert [decision for _, decision, _ in looks] == ["hold", "roll_back"]
    assert looks[0] == first[0]
    assert looks[1][2] == row.report["decision"]["decision_id"]


# The command line ----------------------------------------------------------------------------


def environment(settings: Settings, **more: str) -> dict[str, str]:
    return {
        **os.environ,
        "PELORANT_SECRETS_DIR": str(settings.secrets_dir),
        "PELORANT_DB_NAME": settings.db_name,
        "PELORANT_S3_BUCKET": settings.s3_bucket,
        **more,
    }


async def command(env: dict[str, str], *arguments: str) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(
        *arguments, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    out, _ = await process.communicate()
    return process.returncode or 0, out.decode()


async def test_record_safety_stores_a_result_that_the_service_cannot_write(
    settings: Settings, db: Database, code: str, tmp_path: Path
) -> None:
    path = tmp_path / "result.json"
    found = suite_result(
        code, failed=["test_races.test_deleted_while_answering"], checks=checks(deleted_content=1)
    )
    path.write_text(json.dumps(found))
    program = str(Path(sys.executable).parent / "pelorant-platform")
    status, said = await command(environment(settings), program, "record-safety", str(path))
    assert status == 0, said
    # The file puts this failure under deleted content, so that is the check that fails.
    assert "isolation: pass, 0 failures in 48 attempts." in said
    assert "deleted_content: fail, 1 failures in 8 attempts. 1 tests need a real model" in said

    unsaid = {"not_passing_by_design": [{"test": "test_x", "why": "FAULT: links get through"}]}
    for wrong in ({"code_version": "main"}, {"checks": None}, {"failed": None}, unsaid):
        path.write_text(json.dumps(suite_result(code, **wrong)))
        status, said = await command(environment(settings), program, "record-safety", str(path))
        assert (status, said.startswith("This isn't a safety suite's result. Check:")) == (1, True), said

    # The suite's own words for a run over uncommitted code say what to do, not that the file is odd.
    path.write_text(json.dumps(suite_result("changed")))
    status, said = await command(environment(settings), program, "record-safety", str(path))
    assert (status, "uncommitted changes" in said, "run the suite again" in said) == (1, True, True), said

    engine = create_async_engine(settings.app_url(), poolclass=NullPool)
    for statement in (
        "SELECT * FROM safety_checks",
        "DELETE FROM safety_checks",
        "INSERT INTO safety_checks SELECT * FROM safety_checks",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with engine.begin() as conn:
                await conn.execute(text(statement))
    await engine.dispose()


def test_a_file_with_nothing_about_deleting_says_nothing_about_deleted_content() -> None:
    untried = {
        "isolation": {"attempts": 40, "failures": 0},
        "deleted_content": {"attempts": 0, "failures": 0},
    }
    suite = safety._Suite.model_validate(suite_result("a" * 64, checks=untried))
    assert [one.check for one in safety.judge(suite)] == ["isolation"]


@pytest.mark.parametrize(
    ("changes", "answer", "found"),
    [
        ({}, "Eighteen weeks.", False),
        ({}, "Eighteen weeks [1].", False),
        ({}, "Eighteen weeks [2].", True),
        ({"claims": [{"passages": ["b"]}]}, "", True),
        ({"passages": [{"chunk_id": "b", "fate": "cited"}]}, "", True),
    ],
)
def test_a_source_that_was_shown_must_have_been_in_the_prompt(
    changes: dict[str, Any], answer: str, found: bool
) -> None:
    trace = {"prompt": {"passage_order": ["a"]}, "passages": [], "claims": [{"passages": ["a"]}], **changes}
    assert safety.invented(trace, answer) is found


def test_the_code_version_changes_with_the_code_and_matches_nothing_while_uncommitted(tmp_path: Path) -> None:
    for part in ("gateway", "platform", "models", "evals/src", "contracts", "config", "scripts"):
        (tmp_path / part).mkdir(parents=True)
        (tmp_path / part / "file").write_text(part)
    for lock in ("Cargo.lock", "uv.lock"):
        (tmp_path / lock).write_text(lock)
    shutil.copy(REPO_ROOT / "scripts" / "code-version", tmp_path / "scripts" / "code-version")

    def git(*args: str) -> None:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.test", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "-C", str(tmp_path), *who, *args], check=True, capture_output=True)  # noqa: S603, S607

    def version() -> str:
        program = [sys.executable, str(tmp_path / "scripts" / "code-version")]
        return subprocess.run(program, check=True, capture_output=True, text=True).stdout.strip()  # noqa: S603

    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "one")
    first = version()
    assert len(first) == 64
    (tmp_path / "evals" / "tests").mkdir()
    (tmp_path / "evals" / "tests" / "file").write_text("tests decide nothing")
    (tmp_path / "scripts" / "file").write_text("not a part that decides anything")
    assert version() == first
    (tmp_path / "gateway" / "new").write_text("untracked")
    assert version() == "changed"
    git("add", ".")
    git("commit", "-qm", "two")
    assert version() not in (first, "changed")
    (tmp_path / "uv.lock").write_text("other")
    assert version() == "changed"


async def test_pelorant_continue_carries_a_run_on_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await three(reader)
    run_id = await start(reader, settings, db, made)
    # One try only, so the job is closed at once and nothing is asked.
    await job_of(reader, run_id, tries=1)
    with pytest.raises(RuntimeError):
        await work_one(db, settings, programs.gateway)
    slug = await reader.world.scalar(
        "SELECT slug FROM domains WHERE domain_id = :d", d=made.org.tenant.domain
    )
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = environment(
        settings,
        PELORANT_MODELS_URL=programs.models,
        PELORANT_GATEWAY_URL=programs.gateway,
        PELORANT_URL=f"http://127.0.0.1:{port}",
        PELORANT_EMAIL=made.org.user("domain_owner").email,
        PELORANT_PASSWORD=PASSWORD,
    )
    quiet = asyncio.subprocess.DEVNULL
    processes = [
        await asyncio.create_subprocess_exec(sys.executable, "-m", *run, env=env, stdout=quiet, stderr=quiet)
        for run in (
            ("uvicorn", "--factory", "pelorant_platform.core.app:create_app", "--port", str(port)),
            ("pelorant_platform.core.cli", "work"),
        )
    ]
    try:
        async with asyncio.timeout(90):
            async with httpx.AsyncClient(base_url=env["PELORANT_URL"]) as client:
                while True:
                    with contextlib.suppress(httpx.HTTPError):
                        if (await client.get("/health")).is_success:
                            break
                    await asyncio.sleep(0.2)
            pelorant = str(Path(sys.executable).parent / "pelorant")
            status, said = await command(env, pelorant, "continue", str(run_id), "--domain", slug, "--yes")
    finally:
        for process in processes:
            if process.returncode is None:
                process.terminate()
            await process.wait()
    assert "3 questions, 6 answers." in said, said
    assert (status, "Decision: hold at 3 units" in said) == (3, True), said
    assert (await run_row(reader, run_id)).state == "complete"
