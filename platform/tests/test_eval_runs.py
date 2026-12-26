"""Eval runs against the real gateway, Postgres, Qdrant and files. Only the models are stubbed, so
the answers are nonsense: these tests prove the machinery and say nothing about quality."""

import asyncio
import contextlib
import json
import math
import os
import socket
import subprocess
import sys
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx
import pytest
from assay_evals import gate_check
from assay_evals.gate.order import unit_order
from assay_evals.metrics import check, parse_key
from assay_platform.core.context import request_context
from assay_platform.core.db import Database
from assay_platform.core.settings import REPO_ROOT, Settings
from assay_platform.core.tokens import TokenKeys
from assay_platform.files.store import ObjectStore
from assay_platform.runs import job as eval_job
from assay_platform.runs import service
from assay_platform.runs.testsets import in_text
from jsonschema.validators import validator_for
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.eval_worker import work_one
from tests.eval_world import HR, EvalWorld, hr_documents, import_questions, publish
from tests.reads_stack import Publisher, Stack
from tests.support import PASSWORD

SCHEMA = json.loads((REPO_ROOT / "contracts" / "records.schema.json").read_text(encoding="utf-8"))
# A release that refuses everything, and one that answers whatever it finds. With stub models the
# first is right on questions that should be refused and the second is right on almost nothing.
REFUSES = {"threshold": 100_000_000}
ANSWERS = {"threshold": -100_000_000}
LEAVE = [
    {
        "doc_id": "LEAVE",
        "title": "Leave",
        "version": 1,
        "effective_from": date(2020, 1, 1),
        "access": ["all-staff"],
        "text": "## Leave\nStaff get 18 weeks of parental leave.\n",
    }
]


def valid(name: str, value: Any) -> None:
    schema = {"$ref": f"#/$defs/{name}", "$defs": SCHEMA["$defs"]}
    validator_for(SCHEMA)(schema).validate(value)


def question(number: int, **changes: Any) -> dict[str, Any]:
    return {
        "question_id": f"q-{number:03}",
        "text": f"How many weeks of parental leave do staff get, case {number}?",
        "type": "lookup",
        "asker_groups": ["all-staff"],
        "key": {"type": "number", "value": "18", "unit": "week"},
        "evidence": [{"doc_id": "LEAVE", "version": 1, "quote": "18 weeks"}],
        **changes,
    }


def unanswerable(number: int, **changes: Any) -> dict[str, Any]:
    return question(
        number,
        type="unanswerable",
        key={"type": "refusal", "reason": "not_in_sources"},
        evidence=[],
        **changes,
    )


def lines(questions: list[dict[str, Any]]) -> str:
    return "\n".join(json.dumps(q) for q in questions)


async def small(
    publisher: Publisher,
    questions: list[dict[str, Any]],
    *,
    live: dict[str, Any] | None = None,
    candidate: dict[str, Any] | None = None,
) -> EvalWorld:
    made = await publish(
        publisher, LEAVE, live=live or ANSWERS, candidate=candidate or {**ANSWERS, "keep": 4}
    )
    assert (await import_questions(publisher, made, lines(questions)))["problems"] == []
    return made


async def start(
    publisher: Publisher,
    settings: Settings,
    db: Database,
    made: EvalWorld,
    *,
    role: str = "domain_owner",
    look_every: int | None = None,
    **new: Any,
) -> UUID:
    token = (await publisher.api.sign_in(made.org.user(role).email))["access_token"]
    identity = TokenKeys(settings.key("token_signing")).verify(token, "platform")
    wanted = service.NewRun(**{"kind": "comparison", "candidate": made.candidate, "test_set": "dev", **new})
    settings = _with_models(settings, publisher.stack)
    async with request_context(db, identity, made.org.tenant.org_id) as ctx:
        result = await service.start(
            ctx, ObjectStore(settings), settings, made.org.tenant.domain, wanted, look_every=look_every
        )
    return UUID(result["run_id"])


def _with_models(settings: Settings, stack: Stack) -> Settings:
    return replace(settings, models_url=stack.models)


async def run_row(publisher: Publisher, run_id: UUID) -> Any:
    rows = await publisher.world.sql(
        "SELECT state, record, config, report FROM eval_runs WHERE run_id = :r", r=run_id
    )
    return rows[0]


async def asked(publisher: Publisher, run_id: UUID) -> Counter[tuple[str, str]]:
    rows = await publisher.world.sql("SELECT question_id, role FROM traces WHERE run_id = :r", r=run_id)
    return Counter((r.question_id, r.role) for r in rows)


async def sessions_left(publisher: Publisher, made: EvalWorld, role: str = "domain_owner") -> int:
    """Sessions that can't be refreshed by anyone: the ones runs ask in outlive a normal sign-in."""
    return int(
        await publisher.world.scalar(
            "SELECT count(*) FROM auth_sessions WHERE user_id = :u AND expires_at > now() + interval '20 days'",
            u=made.org.user(role).user_id,
        )
    )


def after_saving(monkeypatch: pytest.MonkeyPatch, count: int, do: Callable[[], Awaitable[object]]) -> None:
    """Do something to the world once `count` results are saved, in the middle of a run."""
    save = eval_job._Store.save
    saved = 0

    async def save_then(self: Any, result: Any) -> None:
        nonlocal saved
        await save(self, result)
        saved += 1
        if saved == count:
            await do()

    monkeypatch.setattr(eval_job._Store, "save", save_then)


# Surviving a kill, and a report worked out a second way


def _program(settings: Settings, programs: Stack, die_at: int) -> subprocess.Popen[bytes]:
    env = {
        **os.environ,
        "ASSAY_SECRETS_DIR": str(settings.secrets_dir),
        "ASSAY_DB_NAME": settings.db_name,
        "ASSAY_S3_BUCKET": settings.s3_bucket,
        "ASSAY_MODELS_URL": programs.models,
    }
    return subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "tests.eval_worker", programs.gateway, str(die_at), "3", "5"],
        cwd=REPO_ROOT / "platform",
        env=env,
    )


async def _results(publisher: Publisher, run_id: UUID) -> int:
    return int(
        await publisher.world.scalar("SELECT count(*) FROM question_results WHERE run_id = :r", r=run_id)
    )


async def test_a_run_on_the_hr_set_survives_kill_9_and_its_report_adds_up_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await publish(reader, hr_documents(), live=ANSWERS, candidate=REFUSES)
    source = (HR / "questions.dev.jsonl").read_text(encoding="utf-8")
    imported = await import_questions(reader, made, source)
    total = len(source.splitlines())
    assert imported == {"added": total, "changed": 0, "unchanged": 0, "problems": []}
    assert (await import_questions(reader, made, source))["unchanged"] == total

    owner = await reader.api.headers(made.org.user("domain_owner"))
    wanted = {"kind": "comparison", "candidate": made.candidate, "test_set": "dev"}
    estimate = (await reader.api.call("POST", f"{made.base}/runs/estimate", owner, wanted)).json()
    assert estimate["allowed"] is True, estimate
    assert (estimate["questions"], estimate["answers"], estimate["highest_cost_nano"]) == (
        total,
        2 * total,
        0,
    )
    assert (
        await reader.world.scalar(
            "SELECT count(*) FROM eval_runs WHERE org_id = :o", o=made.org.tenant.org_id
        )
        == 0
    )
    reply = await reader.api.call("POST", f"{made.base}/runs", owner, wanted)
    assert reply.status_code == 202, reply.text
    run_id = UUID(reply.json()["run_id"])

    # First death: after the gateway answered and before the result was saved.
    first = _program(settings, programs, die_at=25)
    assert await asyncio.to_thread(first.wait, 120) == -9
    saved, sent = await _results(reader, run_id), sum((await asked(reader, run_id)).values())
    assert saved < sent, "the dangerous moment: an answer was paid for and its result is not saved"
    assert (await run_row(reader, run_id)).state == "running"

    # Second death: from outside, with questions on their way to the gateway.
    second = _program(settings, programs, die_at=0)
    for _ in range(600):
        if await _results(reader, run_id) >= saved + 40:
            break
        await asyncio.sleep(0.05)
    second.kill()
    assert await asyncio.to_thread(second.wait, 30) == -9
    assert saved + 40 <= await _results(reader, run_id) < 2 * total

    third = _program(settings, programs, die_at=0)
    assert await asyncio.to_thread(third.wait, 540) == 0

    counts = await asked(reader, run_id)
    assert len(counts) == 2 * total
    assert set(counts.values()) == {1}, "a question was asked twice"
    assert await _results(reader, run_id) == 2 * total
    row = await run_row(reader, run_id)
    assert row.state == "complete", row.record
    assert await sessions_left(reader, made) == 0
    assert "STUB MODELS" in row.record["hardware"]
    assert row.record["data"] == "fixture"
    valid("report", row.report)
    valid("eval_run", row.record)
    await _check_report(reader, settings, made, run_id, row)

    # The finished report screen reads it through the read routes.
    seen = (await reader.api.call("GET", f"{made.base}/runs/{run_id}", owner)).json()
    assert seen == row.report
    page = await reader.api.call("GET", f"{made.base}/runs/{run_id}/questions?limit=200", owner)
    assert page.status_code == 200, page.text
    valid("report_questions", page.json())
    assert page.json()["total"] == total
    listed = (await reader.api.call("GET", f"{made.base}/runs", owner)).json()
    assert [(r["run_id"], r["decision"], r["units"]) for r in listed] == [
        (str(run_id), row.report["decision"]["decision"], total)
    ]
    sets = (await reader.api.call("GET", f"{made.base}/test-sets", owner)).json()
    assert [(s["set"], s["questions"], s["version"]) for s in sets] == [
        ("dev", total, row.record["test_set_version"])
    ]


def _close(found: float | None, expected: float | None) -> None:
    assert (found is None) == (expected is None), (found, expected)
    if found is not None and expected is not None:
        assert math.isclose(found, expected, abs_tol=1e-9), (found, expected)


async def _check_report(
    reader: Publisher, settings: Settings, made: EvalWorld, run_id: UUID, row: Any
) -> None:
    """Work the report out again from the stored rows, sharing no code with the run."""
    sql = reader.world.sql
    results = await sql("SELECT * FROM question_results WHERE run_id = :r", r=run_id)
    traces = {
        t.trace_id: t.record
        for t in await sql("SELECT trace_id, record FROM traces WHERE run_id = :r", r=run_id)
    }
    bodies = {
        q.question_id: q.body
        for q in await sql(
            "SELECT question_id, body FROM test_questions WHERE org_id = :o", o=made.org.tenant.org_id
        )
    }
    engine = create_async_engine(settings.owner_url(), poolclass=NullPool)
    async with engine.connect() as conn:
        files = await ObjectStore(settings).for_org(conn, made.org.tenant.org_id)
    await engine.dispose()

    score: dict[tuple[str, str], float] = {}
    failed: dict[tuple[str, str], str | None] = {}
    took: dict[tuple[str, str], float] = {}
    for r in results:
        trace, body = traces[r.trace_id], bodies[r.question_id]
        answer = ""
        if trace["answer"] and trace["answer"]["text_ref"]:
            key = f"org/{made.org.tenant.org_id}/artifact/{trace['answer']['text_ref']}"
            answer = (await files.get(key)).decode()
        verdict = check(parse_key(body["key"]), trace["outcome"], answer, body["text"]).verdict
        broke = trace["outcome"] not in ("answered", "refused")
        side = (r.question_id, r.release_role)
        score[side] = 0.0 if broke else float(verdict == "right")
        failed[side] = r.failed
        took[side] = trace["total_us"] / 1000
        assert r.scores["answer.correct"] == score[side], (side, answer, verdict)
        assert (r.failed is not None) == broke, (side, r.failed)
    assert len({score[q, "live"] - score[q, "candidate"] for q in bodies}) > 1, "nothing differs to compare"

    units = {q: b["cluster_id"] or q for q, b in bodies.items()}
    roles = ("live", "candidate")
    reference = gate_check.decide(
        {
            "config": row.config,
            "run": {
                "run_id": str(run_id),
                "decision_id": str(uuid7()),
                "stage": "offline",
                "decided_at": "2026-01-01T00:00:00Z",
                "state": "complete",
                "judge_same_family": None,
            },
            "hard_checks": dict.fromkeys(row.config["hard_checks"], "not_run"),
            "questions": [
                {
                    "question_id": q,
                    "unit_id": units[q],
                    "groups": [bodies[q]["type"]],
                    "accepted": False,
                    **{
                        role: {"score": score[q, role], "latency_ms": took[q, role], "failed": failed[q, role], "human": None}
                        for role in roles
                    },
                }
                for q in sorted(bodies)
            ],
        }
    )  # fmt: skip
    decision = row.report["decision"]
    for part in ("decision", "look", "units", "config_sha256"):
        assert decision[part] == reference[part], part
    intervals = {(i["series"], i.get("group")): i for i in reference["looks"][-1]["intervals"]}
    for found in decision["looks"][-1]["intervals"]:
        expected = intervals[found["series"], found.get("group")]
        for part in ("units", "mean", "lower", "upper", "alarm_upper"):
            _close(found[part], expected[part])

    rows = {r["group"]: r for r in row.report["rows"]}
    assert set(rows) == {"all", *(b["type"] for b in bodies.values())}
    for group, found in rows.items():
        mine = [q for q in bodies if group == "all" or bodies[q]["type"] == group]
        by_unit: dict[str, list[float]] = {}
        for q in mine:
            by_unit.setdefault(units[q], []).append(score[q, "candidate"] - score[q, "live"])
        deltas = [sum(v) / len(v) for v in by_unit.values()]
        assert (found["questions"], found["units"]) == (len(mine), len(by_unit))
        _close(found["live"], sum(score[q, "live"] for q in mine) / len(mine))
        _close(found["candidate"], sum(score[q, "candidate"] for q in mine) / len(mine))
        _close(found["change"], sum(deltas) / len(deltas))
        series = ("primary", None) if group == "all" else ("group", group)
        if len(mine) < 30:
            assert (found["state"], found["lower"], found["upper"]) == ("too_few", None, None)
            continue
        if series in intervals:
            lower, upper = intervals[series]["lower"], intervals[series]["upper"]
        else:
            lower, upper = gate_check.interval(deltas)
        _close(found["lower"], lower)
        _close(found["upper"], upper)

    changed = Counter((score[q, "live"], score[q, "candidate"]) for q in bodies)
    assert row.report["questions_changed"] == {
        "fixed": changed[0.0, 1.0],
        "introduced": changed[1.0, 0.0],
        "still_failing": changed[0.0, 0.0],
        "still_right": changed[1.0, 1.0],
    }
    speed = {s["unit"]: s for s in row.report["speed_cost"]}
    for role in roles:
        mine_traces = [traces[r.trace_id] for r in results if r.release_role == role]
        ordered = sorted(t["total_us"] / 1000 for t in mine_traces)
        _close(speed["ms"][role], ordered[math.ceil(len(ordered) * 0.95) - 1])
        _close(speed["nano_usd"][role], sum(t["cost_nano"] for t in mine_traces) / len(mine_traces))
        sent = sum(c["input_tokens"] for t in mine_traces for c in t["calls"])
        _close(speed["tokens"][role], sent / len(mine_traces))
        within = [
            failed[q, role] is None and took[q, role] <= row.config["latency_budget_ms"] for q in bodies
        ]
        _close(row.report["on_time"][role], sum(within) / len(within))
    assert row.record["cost_nano"] == sum(t["cost_nano"] for t in traces.values())
    assert row.record["trace_complete_bp"] == sum(t["complete"] for t in traces.values()) * 10_000 // len(
        traces
    )
    stages = {(m["metric"], m["group"]) for m in row.report["stage_metrics"]["candidate"]}
    assert ("answer.correct", "all") in stages


# Stopping


async def test_a_run_stops_at_the_first_look_that_decides_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await small(reader, [unanswerable(n) for n in range(100)], live=REFUSES, candidate=ANSWERS)
    # Only accepted questions can decide anything. A person accepts them; here it is done for them.
    await reader.world.sql(
        "UPDATE test_questions SET accepted_by = :u, accepted_at = now() WHERE org_id = :o",
        u=made.org.user("org_admin").user_id,
        o=made.org.tenant.org_id,
    )
    run_id = await start(reader, settings, db, made, look_every=20)
    await work_one(db, settings, programs.gateway)

    row = await run_row(reader, run_id)
    decision = row.report["decision"]
    assert (row.state, decision["decision"]) == ("complete", "roll_back"), row.record
    assert decision["units"] < 100
    counts = await asked(reader, run_id)
    assert sum(counts.values()) == 2 * decision["units"], "asked past the look that decided"

    # The reference gate, given the whole set in the recorded order, stops at the same look.
    order = gate_check.unit_order(row.config["seed"], [f"q-{n:03}" for n in range(100)])
    assert {q for q, _ in counts} == set(order[: decision["units"]])
    results = {
        (r.question_id, r.release_role): r
        for r in await reader.world.sql("SELECT * FROM question_results WHERE run_id = :r", r=run_id)
    }

    def side(unit: str, role: str) -> dict[str, Any]:
        found = results.get((unit, role))
        # What an unasked question would have said doesn't matter: a final look never reopens.
        right = found.scores["answer.correct"] if found else float(role == "live")
        return {"score": right, "latency_ms": 1.0, "failed": None, "human": None}

    reference = gate_check.decide(
        {
            "config": row.config,
            "run": {
                "run_id": str(run_id), "decision_id": str(uuid7()), "stage": "offline",
                "decided_at": "2026-01-01T00:00:00Z", "state": "complete", "judge_same_family": None,
            },
            "hard_checks": dict.fromkeys(row.config["hard_checks"], "not_run"),
            "questions": [
                {"question_id": u, "unit_id": u, "groups": ["unanswerable"], "accepted": True,
                 "live": side(u, "live"), "candidate": side(u, "candidate")}
                for u in order
            ],
        }
    )  # fmt: skip
    assert (reference["decision"], reference["look"], reference["units"]) == (
        decision["decision"], decision["look"], decision["units"]
    )  # fmt: skip
    looks = await reader.world.sql(
        "SELECT look, decision FROM gate_decisions WHERE run_id = :r ORDER BY look", r=run_id
    )
    assert [x.look for x in looks] == list(range(1, decision["look"] + 1))


async def test_max_units_limits_what_is_asked_and_a_single_run_makes_no_claim_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Six questions in five units: one unit has two.
    made = await small(reader, [question(n, cluster_id="pair" if n < 2 else None) for n in range(6)])
    owner = await reader.api.headers(made.org.user("domain_owner"))
    wanted = {"kind": "single", "test_set": "dev", "max_units": 3}
    priced: list[int] = []
    cost = service._highest_cost

    async def counted(*args: Any) -> tuple[int, int]:
        priced.append(len(args[3]))  # the stub has no prices, so see which questions were priced
        return await cost(*args)

    monkeypatch.setattr(service, "_highest_cost", counted)
    estimate = (await reader.api.call("POST", f"{made.base}/runs/estimate", owner, wanted)).json()
    # The ceiling is for the three units that hold the most, not for the whole set.
    assert (estimate["units"], estimate["questions"], estimate["answers"]) == (3, 4, 4), estimate
    assert priced == [4]
    made = await small(reader, [question(n) for n in range(6)])
    run_id = await start(reader, settings, db, made, kind="single", candidate=None, max_units=4)
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert row.state == "complete", row.record
    assert sum((await asked(reader, run_id)).values()) == 4
    valid("report", row.report)
    assert row.report["decision"] is None
    top = row.report["rows"][0]
    assert (top["questions"], top["candidate"], top["change"], top["state"]) == (4, None, None, "too_few")


async def shipped_worker(
    reader: Publisher, programs: Stack, settings: Settings, run_id: UUID, secrets: Path
) -> Any:
    """`assay-platform work` as a process of its own, told where things are by the environment,
    until the run is over. Only the model layer behind the gateway is a stub."""
    env = os.environ | {
        "ASSAY_SECRETS_DIR": str(secrets),
        "ASSAY_DB_NAME": settings.db_name,
        "ASSAY_S3_BUCKET": settings.s3_bucket,
        "ASSAY_MODELS_URL": programs.models,
        "ASSAY_GATEWAY_URL": programs.gateway,
    }
    worker = await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "assay_platform.core.cli", "work", "--only", "eval.run"),
        env=env,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(60):
            while True:
                row = await run_row(reader, run_id)
                job = await reader.world.sql(
                    "SELECT state, progress FROM jobs WHERE payload->>'run_id' = :r", r=str(run_id)
                )
                if job[0].state not in ("queued", "running"):
                    return row, job[0]
                assert worker.returncode is None, "the worker stopped"
                await asyncio.sleep(0.2)
    finally:
        if worker.returncode is None:
            worker.terminate()
        await worker.wait()


@pytest.mark.parametrize(
    ("quote", "text", "found"),
    [
        ("| Governor | 4 |", "Role | Days\nGovernor | 4\n", "Governor | 4"),
        ("| Governor   | 4 |", "| Governor   | 4 |\n", "| Governor   | 4 |"),
        ("| Governor | 4 |", "Governor | 5\n", None),
        ("4 days |", "4 days\n", None),
        ("||", "a\n", None),
        ("| Governor | 4 |\n| Clerk | 2 |", "Governor | 4\nClerk | 2\n", None),
    ],
)
def test_a_table_row_is_found_as_the_parser_wrote_it(quote: str, text: str, found: str | None) -> None:
    assert in_text(quote, text) == found


async def test_the_worker_as_shipped_runs_an_eval_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await small(reader, [question(n) for n in range(2)])
    run_id = await start(reader, settings, db, made)
    row, job = await shipped_worker(reader, programs, settings, run_id, settings.secrets_dir / "evaluator")
    assert row.state == "complete", row.record
    assert (job.state, job.progress) == ("done", {"done": 4, "total": 4, "stage": "asking"})
    assert sum((await asked(reader, run_id)).values()) == 4


async def test_a_worker_without_the_signing_key_says_so_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    """The secrets compose.yaml gives the worker that reads uploaded files."""
    made = await small(reader, [question(n) for n in range(2)])
    run_id = await start(reader, settings, db, made)
    row, job = await shipped_worker(reader, programs, settings, run_id, settings.secrets_dir / "gateway")
    assert (row.state, job.state) == ("incomplete", "done")
    assert "token_signing" in row.record["incomplete_reason"]
    assert not await asked(reader, run_id)


async def test_assay_eval_and_compare_work_against_the_running_platform_stubbed(
    reader: Publisher, programs: Stack, settings: Settings
) -> None:
    """The commands as typed, the platform and its worker as processes, a stub model layer."""
    made = await small(reader, [question(n) for n in range(3)])
    imported = await reader.api.call(
        "POST",
        f"{made.base}/test-sets",
        await reader.api.headers(made.org.user("org_admin")),
        {"set": "sealed", "name": "s", "lines": lines([question(10), question(11)])},
    )
    assert imported.status_code == 200, imported.text
    slug = await reader.world.scalar(
        "SELECT slug FROM domains WHERE domain_id = :d", d=made.org.tenant.domain
    )
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = os.environ | {
        "ASSAY_SECRETS_DIR": str(settings.secrets_dir),
        "ASSAY_DB_NAME": settings.db_name,
        "ASSAY_S3_BUCKET": settings.s3_bucket,
        "ASSAY_MODELS_URL": programs.models,
        "ASSAY_GATEWAY_URL": programs.gateway,
        "ASSAY_URL": f"http://127.0.0.1:{port}",
        "ASSAY_EMAIL": made.org.user("domain_owner").email,
        "ASSAY_PASSWORD": PASSWORD,
    }
    quiet = asyncio.subprocess.DEVNULL
    processes = [
        await asyncio.create_subprocess_exec(
            sys.executable, "-m", *command, env=env, stdout=quiet, stderr=quiet
        )
        for command in (
            ("uvicorn", "--factory", "assay_platform.core.app:create_app", "--port", str(port)),
            ("assay_platform.core.cli", "work"),
        )
    ]
    try:
        async with asyncio.timeout(90):
            async with httpx.AsyncClient(base_url=env["ASSAY_URL"]) as client:
                while True:
                    with contextlib.suppress(httpx.HTTPError):
                        if (await client.get("/health")).is_success:
                            break
                    await asyncio.sleep(0.2)
            for arguments, code, said in (
                (["eval"], 0, "3 questions, 3 answers."),
                # Stub answers, two questions and unrun hard checks: the gate holds.
                (["compare", made.candidate], 3, "Decision: hold at 2 units"),
            ):
                command = await asyncio.create_subprocess_exec(
                    str(Path(sys.executable).parent / "assay"),
                    *arguments,
                    "--domain",
                    slug,
                    "--yes",
                    env=env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                out, err = await command.communicate()
                assert command.returncode == code, (out.decode(), err.decode())
                assert said in out.decode(), out.decode()
                assert "complete. STUB MODELS: not a quality result" in out.decode()
    finally:
        for process in processes:
            if process.returncode is None:
                process.terminate()
            await process.wait()


# A passing failure is waited out, and an incomplete run can be continued

DOWN = "Leave, case 1? [[stub:server_error]]"


def one_down() -> list[dict[str, Any]]:
    """Six questions, one of which the model provider always fails on."""
    return [question(n, **({"text": DOWN} if n == 1 else {})) for n in range(6)]


async def continue_it(reader: Publisher, made: EvalWorld, run_id: UUID, role: str = "domain_owner") -> Any:
    headers = await reader.api.headers(made.org.user(role))
    return await reader.api.call("POST", f"{made.base}/runs/{run_id}/continue", headers)


async def what_is_left(reader: Publisher, made: EvalWorld, run_id: UUID) -> dict[str, Any]:
    headers = await reader.api.headers(made.org.user("domain_owner"))
    reply = await reader.api.call("GET", f"{made.base}/runs/{run_id}/continue", headers)
    assert reply.status_code == 200, reply.text
    valid_estimate: dict[str, Any] = reply.json()
    return valid_estimate


async def saved_looks(reader: Publisher, run_id: UUID) -> list[tuple[int, str, str]]:
    rows = await reader.world.sql(
        "SELECT look, decision, record->>'decision_id' AS id FROM gate_decisions WHERE run_id = :r "
        "ORDER BY look",
        r=run_id,
    )
    return [(r.look, r.decision, r.id) for r in rows]


async def test_a_passing_failure_is_tried_four_times_and_again_after_continuing_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = await small(reader, one_down())
    # One question is asked at a time, so the failing one must not come first: others have to be
    # answered before it, or nothing here could be asked twice.
    units = [q["question_id"] for q in one_down()]
    seed = next(n for n in range(1_000) if unit_order(n, units).index(units[1]) == 2)
    monkeypatch.setattr("assay_platform.runs.service.secrets.randbits", lambda _: seed)
    run_id = await start(reader, settings, db, made, look_every=1)
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert row.state == "incomplete", row.record
    assert "Continue the run" in row.record["incomplete_reason"]
    first = await asked(reader, run_id)
    bad = {side: n for side, n in first.items() if side[0] == "q-001"}
    assert bad
    assert set(bad.values()) == {4}, "one try and three more"
    others = {side: n for side, n in first.items() if side[0] != "q-001"}
    assert len({question for question, _ in others}) == 2
    assert set(others.values()) == {1}
    kept = await saved_looks(reader, run_id)
    assert [look for look, _, _ in kept if look < 0] == [-1], "the interruption is kept, out of the way"

    left = await what_is_left(reader, made, run_id)
    saved = int(
        await reader.world.scalar("SELECT count(*) FROM question_results WHERE run_id = :r", r=run_id)
    )
    assert (left["allowed"], left["answers"]) == (True, 12 - saved), left

    # Two people press at once: one job.
    replies = await asyncio.gather(
        continue_it(reader, made, run_id), continue_it(reader, made, run_id, "org_admin")
    )
    assert sorted(r.status_code for r in replies) == [202, 409], [r.text for r in replies]
    waiting = await reader.world.scalar(
        "SELECT count(*) FROM jobs WHERE payload->>'run_id' = :r AND state = 'queued'", r=str(run_id)
    )
    assert waiting == 1
    row = await run_row(reader, run_id)
    assert (row.state, row.record["finished_at"]) == ("queued", None)
    assert "incomplete_reason" not in row.record
    assert row.report["run"]["state"] == "queued"
    await work_one(db, settings, programs.gateway)
    after = await asked(reader, run_id)
    # The failing question had all its tries again. Nothing answered was asked a second time.
    assert {after[side] for side in bad} == {8}
    assert {side: n for side, n in after.items() if side[0] != "q-001"} == others
    assert (await run_row(reader, run_id)).state == "incomplete"
    now = await saved_looks(reader, run_id)
    assert set(kept) <= set(now), "a saved look was changed"
    assert [look for look, _, _ in now if look < 0] == [-2, -1]


async def test_a_kill_in_a_pause_does_not_start_the_count_again_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await small(reader, [question(1, text=DOWN)])
    run_id = await start(reader, settings, db, made, kind="single", candidate=None)
    env = os.environ | {
        "ASSAY_SECRETS_DIR": str(settings.secrets_dir),
        "ASSAY_DB_NAME": settings.db_name,
        "ASSAY_S3_BUCKET": settings.s3_bucket,
        "ASSAY_MODELS_URL": programs.models,
    }
    worker = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "tests.eval_worker", programs.gateway, "0", "3", "0.5", "600",
        cwd=REPO_ROOT / "platform", env=env,
    )  # fmt: skip
    try:
        async with asyncio.timeout(60):
            while True:
                stage = await reader.world.scalar(
                    "SELECT progress->>'stage' FROM jobs WHERE payload->>'run_id' = :r", r=str(run_id)
                )
                if stage == "waiting":
                    break
                assert worker.returncode is None, "the worker stopped"
                await asyncio.sleep(0.1)
    finally:
        worker.kill()
        await worker.wait()
    assert sum((await asked(reader, run_id)).values()) == 1
    async with asyncio.timeout(60):
        while await work_one(db, settings, programs.gateway, lease=3) is None:  # noqa: ASYNC110
            await asyncio.sleep(0.2)
    assert sum((await asked(reader, run_id)).values()) == 4
    assert (await run_row(reader, run_id)).state == "incomplete"


async def test_a_continued_run_keeps_its_answers_and_decides_as_the_reference_gate_does_stubbed(
    reader: Publisher,
    programs: Stack,
    settings: Settings,
    db: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = await small(reader, [question(n) for n in range(30)])
    imported = await reader.api.call(
        "POST",
        f"{made.base}/test-sets",
        await reader.api.headers(made.org.user("org_admin")),
        {"set": "sealed", "name": "s", "lines": lines([question(n) for n in range(40, 60)])},
    )
    assert imported.status_code == 200, imported.text
    run_id = await start(reader, settings, db, made, test_set="sealed", look_every=5)

    async def sign_out() -> None:
        headers = await reader.api.headers(made.org.user("domain_owner"))
        assert (await reader.api.call("POST", "/auth/sign-out-everywhere", headers)).status_code == 204

    with monkeypatch.context() as patch:
        after_saving(patch, 15, sign_out)
        await work_one(db, settings, programs.gateway)
    assert (await run_row(reader, run_id)).state == "incomplete"
    kept = await saved_looks(reader, run_id)
    assert [look for look, _, _ in kept if look > 0], "no look was saved before the interruption"
    before = await asked(reader, run_id)

    reply = await continue_it(reader, made, run_id)
    assert reply.status_code == 202, reply.text
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert row.state == "complete", row.record
    assert set((await asked(reader, run_id)).values()) == {1}
    assert sum((await asked(reader, run_id)).values()) == 40 > sum(before.values())
    assert set(kept) <= set(await saved_looks(reader, run_id))
    # Stub answers are wrong either way and nobody accepted a question, so the gate holds at the end.
    assert (row.report["decision"]["decision"], row.report["decision"]["units"]) == ("hold", 20)
    assert [look["units"] for look in row.report["decision"]["looks"]] == [5, 10, 15, 20]
    looks = await reader.world.scalar("SELECT count(*) FROM sealed_looks WHERE run_id = :r", r=run_id)
    assert looks == 1, "continuing is not another look at a sealed set"
    assert await sessions_left(reader, made) == 0
    assert (await continue_it(reader, made, run_id)).status_code == 409


@pytest.mark.parametrize("gone", ["release", "test_set", "group", "stopped_by_a_person"])
async def test_continuing_is_refused_when_the_run_cannot_go_on_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, gone: str
) -> None:
    made = await small(reader, one_down())
    run_id = await start(reader, settings, db, made)
    if gone == "stopped_by_a_person":
        headers = await reader.api.headers(made.org.user("org_admin"))
        assert (await reader.api.call("POST", f"{made.base}/runs/{run_id}/stop", headers)).status_code == 204
    await work_one(db, settings, programs.gateway)
    org = made.org.tenant.org_id
    if gone == "release":
        # The database won't let a release go while a run names it, so name one that isn't there.
        await reader.world.sql(
            "UPDATE eval_runs SET record = jsonb_set(record, '{candidate_release}', to_jsonb(CAST(:r AS text))) "
            "WHERE org_id = :o",
            o=org,
            r="f" * 64,
        )
    elif gone == "test_set":
        await reader.world.sql("UPDATE test_questions SET retired_at = now() WHERE org_id = :o", o=org)
    elif gone == "group":
        await reader.world.sql(
            "UPDATE groups SET name = 'renamed' WHERE org_id = :o AND name = 'all-staff'", o=org
        )
    reply = await continue_it(reader, made, run_id)
    assert reply.status_code == 409, reply.text
    left = await what_is_left(reader, made, run_id)
    assert (left["allowed"], left["reason"]) == (False, reply.json()["error"]["message"])
    words = {
        "release": "release",
        "test_set": "set has gone",
        "group": "group",
        "stopped_by_a_person": "stopped",
    }
    assert words[gone] in left["reason"]


# What counts against a release, and what says nothing about it


async def test_timeouts_and_broken_answers_are_wrong_answers_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await small(
        reader,
        [
            question(1, text="How long is parental leave? [[stub:broken_stream]]"),
            question(2, text="How long is leave for parents? [[stub:delay_ms=35000]]"),
            question(3),
        ],
    )
    run_id = await start(reader, settings, db, made)
    await work_one(db, settings, programs.gateway, lease=60)
    row = await run_row(reader, run_id)
    assert row.state == "complete", row.record
    found = await reader.world.sql(
        "SELECT question_id, failed, scores FROM question_results WHERE run_id = :r", r=run_id
    )
    by_question = {(r.question_id, r.failed is not None, r.scores["answer.correct"]) for r in found}
    assert {("q-001", True, 0.0), ("q-002", True, 0.0)} <= by_question, found
    assert ("q-003", False, 0.0) in by_question
    assert row.report["rows"][0]["questions"] == 3


async def test_being_told_to_slow_down_is_waited_out_and_counts_against_nobody_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await small(reader, [question(n) for n in range(3)])
    run_id = await start(reader, settings, db, made)
    # Use up the runner's minute. The gateway counts a request before it reads it.
    token = (await reader.api.sign_in(made.org.user("domain_owner").email))["gateway_token"]
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(base_url=programs.gateway, timeout=30) as client:
        for _ in range(400):
            refused = await client.post("/v1/ask", json={}, headers=headers)
            if refused.status_code == 429:
                break
    assert refused.status_code == 429
    assert "retry-after" in refused.headers
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert row.state == "complete", row.record
    found = await reader.world.sql("SELECT failed FROM question_results WHERE run_id = :r", r=run_id)
    assert [f.failed for f in found] == [None] * 6


@pytest.mark.parametrize("why", ["provider_down", "wrong_model"])
async def test_an_outage_stops_the_run_and_counts_against_nobody_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, why: str
) -> None:
    questions = [question(n) for n in range(4)]
    if why == "provider_down":
        questions = [question(n, text=f"Leave, case {n}? [[stub:server_error]]") for n in range(4)]
    made = await small(reader, questions)
    if why == "wrong_model":
        # The candidate pins a reranker that the model layer isn't serving.
        await reader.world.sql(
            "UPDATE releases SET manifest = jsonb_set(manifest, '{reranker,model}', '\"other\"') "
            "WHERE release_id = :r",
            r=made.candidate,
        )
        made = EvalWorld(made.org, made.live, await _rehash(reader, made.candidate))
    run_id = await start(reader, settings, db, made)
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert row.state == "incomplete", row.record
    assert "model service" in row.record["incomplete_reason"]
    assert row.report["decision"]["decision"] == "hold"
    bad = await reader.world.sql(
        "SELECT 1 FROM question_results q JOIN traces t ON t.trace_id = q.trace_id WHERE q.run_id = :r "
        "AND EXISTS (SELECT 1 FROM jsonb_array_elements(t.record->'stages') s WHERE s->>'error_code' "
        "IN ('provider_error', 'model_mismatch'))",
        r=run_id,
    )
    assert bad == [], "an answer spoiled by an outage was saved as a result"


async def _rehash(reader: Publisher, release_id: str) -> str:
    """A release is named by its manifest's hash, and the gateway checks it."""
    import hashlib

    import rfc8785

    made = await reader.world.scalar("SELECT manifest FROM releases WHERE release_id = :r", r=release_id)
    new = hashlib.sha256(rfc8785.dumps(made)).hexdigest()
    await reader.world.sql(
        "UPDATE releases SET release_id = :n, config_id = :n WHERE release_id = :r", n=new, r=release_id
    )
    return new


async def test_evidence_that_is_not_in_the_text_is_reported_and_counts_as_a_failure_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await publish(reader, LEAVE, live=REFUSES, candidate={**REFUSES, "keep": 4})
    imported = await import_questions(
        reader,
        made,
        lines(
            [
                question(1, evidence=[{"doc_id": "LEAVE", "version": 1, "quote": "19 weeks"}]),
                question(2, asker_groups=["nobody"]),
                question(3, evidence=[{"doc_id": "GONE", "version": 1, "quote": "x"}]),
                question(4, evidence=[{"doc_id": "LEAVE", "version": 7, "quote": "18 weeks"}]),
                question(5, accepted_by=str(uuid7())),
            ]
        )
        + "\nnot json\n",
    )
    assert imported["added"] == 2
    assert sorted((p["question_id"], p["problem"]) for p in imported["problems"]) == [
        ("line 6", "bad_format"),
        ("q-001", "evidence_not_found"),
        ("q-002", "unknown_group"),
        ("q-003", "unknown_document"),
        ("q-004", "unknown_document"),
    ]
    assert (
        await reader.world.scalar(
            "SELECT count(*) FROM test_questions WHERE org_id = :o AND accepted_by IS NOT NULL",
            o=made.org.tenant.org_id,
        )
        == 0
    ), "a file accepted a question"
    marks = await reader.world.sql(
        "SELECT question_id, body->>'evidence_not_found' AS mark FROM test_questions WHERE org_id = :o "
        "ORDER BY question_id",
        o=made.org.tenant.org_id,
    )
    assert [(m.question_id, m.mark) for m in marks] == [("q-001", "true"), ("q-005", "false")]
    # The mark itself counts, even where a release's own text does hold the quote.
    await reader.world.sql(
        "UPDATE test_questions SET body = jsonb_set(body, '{evidence_not_found}', 'true') "
        "WHERE org_id = :o AND question_id = 'q-005'",
        o=made.org.tenant.org_id,
    )
    run_id = await start(reader, settings, db, made)
    await work_one(db, settings, programs.gateway)
    failed = await reader.world.sql("SELECT failed FROM question_results WHERE run_id = :r", r=run_id)
    assert [f.failed for f in failed] == ["evidence_not_found"] * 4
    assert (await run_row(reader, run_id)).report["rows"][0]["questions"] == 2


# The borrowed access


@pytest.mark.parametrize(
    ("attack", "reason"),
    [
        ("removed", "signed out everywhere or was removed"),
        ("signed_out", "signed out everywhere or was removed"),
        ("role_taken", "may no longer ask as a release"),
        ("group_taken", "no longer in every group"),
        ("stopped", "Someone stopped the run"),
    ],
)
async def test_a_run_ends_when_the_person_it_borrows_from_loses_the_right_stubbed(
    reader: Publisher,
    programs: Stack,
    settings: Settings,
    db: Database,
    monkeypatch: pytest.MonkeyPatch,
    attack: str,
    reason: str,
) -> None:
    made = await small(reader, [question(n) for n in range(30)])
    run_id = await start(reader, settings, db, made)
    tenant, runner = made.org.tenant, made.org.user("domain_owner")
    admin = await reader.api.headers(made.org.user("org_admin"))

    async def lose_it() -> None:
        base = f"/organisations/{tenant.org_id}"
        if attack == "removed":
            reply = await reader.api.call("DELETE", f"{base}/members/{runner.user_id}", admin)
        elif attack == "signed_out":
            own = await reader.api.headers(runner)
            reply = await reader.api.call("POST", "/auth/sign-out-everywhere", own)
        elif attack == "role_taken":
            query = f"user_id={runner.user_id}&role=domain_owner&domain_id={tenant.domain}"
            reply = await reader.api.call("DELETE", f"{base}/roles?{query}", admin)
        elif attack == "group_taken":
            group = await reader.world.scalar(
                "SELECT group_id FROM groups WHERE org_id = :o AND name = 'all-staff'", o=tenant.org_id
            )
            reply = await reader.api.call("DELETE", f"{base}/groups/{group}/members/{runner.user_id}", admin)
        else:
            reply = await reader.api.call("POST", f"{made.base}/runs/{run_id}/stop", admin)
        assert reply.status_code == 204, reply.text
        lost.append(datetime.now(UTC))

    lost: list[datetime] = []
    after_saving(monkeypatch, 4, lose_it)
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert row.state == "incomplete", row.record
    assert reason in row.record["incomplete_reason"]
    # Other questions go on while the request that takes the access away is being made. Once it
    # has been answered, at most a question already past its check can still arrive.
    assert 4 <= sum((await asked(reader, run_id)).values()) < 60
    late = await reader.world.scalar(
        "SELECT count(*) FROM traces WHERE run_id = :r AND started_at > :t",
        r=run_id,
        t=lost[0] + timedelta(seconds=1),
    )
    assert late == 0
    assert row.report["decision"]["decision"] == "hold"
    assert await sessions_left(reader, made) == 0


async def test_another_organisation_or_domain_is_not_found_and_a_job_cannot_borrow_a_session_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await small(reader, [question(1)])
    other = await small(reader, [question(1)])
    theirs = await reader.api.headers(other.org.user("org_admin"))
    wanted = {"kind": "comparison", "candidate": made.candidate, "test_set": "dev"}
    for method, path, body in (
        ("GET", "/test-sets", None),
        ("POST", "/test-sets", {"set": "dev", "name": "x", "lines": lines([question(9)])}),
        ("POST", "/runs/estimate", wanted),
        ("POST", "/runs", wanted),
        ("POST", f"/runs/{uuid7()}/stop", None),
    ):
        reply = await reader.api.call(method, f"{made.base}{path}", theirs, body)
        assert reply.status_code == 404, (method, path, reply.text)

    # A release of another organisation is no candidate here.
    mine = await reader.api.headers(made.org.user("org_admin"))
    wanted["candidate"] = other.candidate
    reply = await reader.api.call("POST", f"{made.base}/runs", mine, wanted)
    assert reply.status_code == 404, reply.text

    # Nor is a release of another domain in the same organisation, even for its admin.
    tenant = made.org.tenant
    ids = {"o": tenant.org_id, "d": tenant.other_domain}
    await reader.world.sql(
        "INSERT INTO indexes (org_id, domain_id, index_id, collection, state) VALUES (:o, :d, 'ix', 'c', 'ready')",
        **ids,
    )
    await reader.world.sql(
        "INSERT INTO releases (org_id, domain_id, release_id, config_id, index_id, number, manifest) "
        "SELECT org_id, :d, :r, :r, index_id, 9, manifest FROM releases WHERE org_id = :o AND release_id = :from",
        r="e" * 64,
        **ids,
        **{"from": made.candidate},
    )
    wanted["candidate"] = "e" * 64
    reply = await reader.api.call("POST", f"{made.base}/runs", mine, wanted)
    assert reply.status_code == 404, reply.text

    for role in ("member", "reviewer"):
        headers = await reader.api.headers(made.org.user(role))
        reply = await reader.api.call("POST", f"{made.base}/runs/estimate", headers, wanted)
        assert reply.status_code == 403, (role, reply.text)

    # Someone outside the askers' groups would see less than they do, so the run is refused.
    await reader.world.sql(
        "DELETE FROM group_members WHERE user_id = :u", u=made.org.user("domain_owner").user_id
    )
    owner = await reader.api.headers(made.org.user("domain_owner"))
    wanted["candidate"] = made.candidate
    estimate = (await reader.api.call("POST", f"{made.base}/runs/estimate", owner, wanted)).json()
    assert (estimate["allowed"], "all-staff" in estimate["reason"]) == (False, True), estimate
    reply = await reader.api.call("POST", f"{made.base}/runs", owner, wanted)
    assert reply.status_code == 409, reply.text

    # A job whose session is somebody else's asks nothing.
    run_id = await start(reader, settings, db, made, role="org_admin")
    token = (await reader.api.sign_in(other.org.user("org_admin").email))["access_token"]
    stolen = TokenKeys(settings.key("token_signing")).verify(token, "platform").session_id
    await reader.world.sql(
        "UPDATE jobs SET payload = jsonb_set(payload, '{session_id}', to_jsonb(CAST(:s AS text))) "
        "WHERE payload->>'run_id' = :r",
        s=str(stolen),
        r=str(run_id),
    )
    await work_one(db, settings, programs.gateway)
    row = await run_row(reader, run_id)
    assert row.state == "incomplete", row.record
    assert await asked(reader, run_id) == Counter()
    assert await reader.world.sql("SELECT 1 FROM auth_sessions WHERE auth_session_id = :s", s=stolen)


async def test_a_sealed_set_logs_every_look_at_the_start_of_a_run_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await publish(reader, LEAVE, live=ANSWERS, candidate={**ANSWERS, "keep": 4})
    await import_questions(reader, made, lines([question(1)]), "sealed")
    first = await start(reader, settings, db, made, test_set="sealed")
    second = await start(reader, settings, db, made, test_set="sealed")
    looks = await reader.world.sql(
        "SELECT run_id FROM sealed_looks WHERE org_id = :o ORDER BY at", o=made.org.tenant.org_id
    )
    assert [x.run_id for x in looks] == [first, second]
    assert (await run_row(reader, second)).record["sealed_looks"] == 2
    owner = await reader.api.headers(made.org.user("domain_owner"))
    reply = await reader.api.call("GET", f"{made.base}/test-sets", owner)
    assert reply.json()[0]["sealed_looks"] == 2
    assert "parental" not in reply.text, "a sealed question was shown"
    # Nothing else is left to claim from this test.
    await reader.world.sql("DELETE FROM jobs WHERE org_id = :o", o=made.org.tenant.org_id)


async def test_a_question_changed_after_the_start_does_not_change_the_run_stubbed(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await small(reader, [question(1)])
    run_id = await start(reader, settings, db, made)
    before = (await run_row(reader, run_id)).record["test_set_version"]
    changed = await import_questions(reader, made, lines([question(1, text="A different question?")]))
    assert changed["changed"] == 1
    await work_one(db, settings, programs.gateway)
    sent = await reader.world.sql(
        "SELECT record->>'question_ref' AS ref FROM traces WHERE run_id = :r", r=run_id
    )
    import hashlib

    assert {s.ref for s in sent} == {hashlib.sha256(question(1)["text"].encode()).hexdigest()}
    assert (await run_row(reader, run_id)).record["test_set_version"] == before
