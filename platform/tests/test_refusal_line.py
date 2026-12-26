"""The refusal line, read through the platform, against real runs of the real gateway.

The models are stubbed, so the answers say nothing about quality. The stub reranker scores a
passage by how many of the question's words it holds, which gives the scores a real spread.
"""

import json
import os
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID, uuid7

from pelorant_platform.core.db import Database
from pelorant_platform.core.settings import Settings

from tests.eval_worker import work_one
from tests.eval_world import HR, EvalWorld, hr_documents, import_questions, publish
from tests.reads_stack import Publisher, Stack, manifest
from tests.test_eval_runs import ANSWERS, lines, question, run_row, start, unanswerable


@dataclass(frozen=True)
class Answer:
    """What one question of a real run came to, read from the stored rows and nothing else."""

    refused: bool
    right: bool
    failed: str | None
    score: int | None


async def answers(reader: Publisher, run_id: UUID) -> dict[str, Answer]:
    rows = await reader.world.sql(
        "SELECT r.question_id, r.failed, r.scores, t.outcome, t.record FROM question_results r "
        "JOIN traces t ON t.org_id = r.org_id AND t.trace_id = r.trace_id WHERE r.run_id = :r",
        r=run_id,
    )
    out = {}
    for row in rows:
        packed = [p["rerank_score"] for p in row.record["passages"] if p["prompt_position"] is not None]
        scored = [s for s in packed if s is not None]
        out[row.question_id] = Answer(
            row.outcome == "refused",
            row.scores["answer.correct"] == 1,
            row.failed,
            max(scored, default=None),
        )
    return out


def counts(found: Mapping[str, Answer], should_refuse: Mapping[str, bool]) -> dict[str, int]:
    made: Counter[str] = Counter()
    for question_id, a in found.items():
        if a.right:
            made["right"] += 1
        elif a.failed:
            made["failed"] += 1
        elif a.refused and not should_refuse[question_id]:
            made["wrongly_refused"] += 1
        else:
            made["wrong_shown"] += 1
    return {k: made[k] for k in ("right", "wrong_shown", "wrongly_refused", "failed")}


async def single_run(
    reader: Publisher, programs: Stack, settings: Settings, db: Database, made: EvalWorld
) -> UUID:
    run_id = await start(reader, settings, db, made, kind="single", candidate=None)
    await work_one(db, settings, programs.gateway)
    assert (await run_row(reader, run_id)).state == "complete"
    return run_id


async def line_of(
    reader: Publisher, made: EvalWorld, run_id: UUID, role: str = "domain_owner"
) -> dict[str, Any]:
    headers = await reader.api.headers(made.org.user(role))
    reply = await reader.api.call("GET", f"{made.base}/runs/{run_id}/refusal-line", headers)
    assert reply.status_code == 200, reply.text
    body: dict[str, Any] = reply.json()
    return body


async def test_a_replayed_line_is_what_a_release_with_that_line_really_does_stubbed_models(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await publish(reader, hr_documents(), live=ANSWERS, candidate={**ANSWERS, "keep": 4})
    # Every fourth question of the dev set; PELORANT_REPLAY_ALL=1 asks all 240, which takes minutes.
    step = 1 if os.environ.get("PELORANT_REPLAY_ALL") == "1" else 4
    every = (HR / "questions.dev.jsonl").read_text(encoding="utf-8").strip().splitlines()
    source = "\n".join(every[::step])
    extra = [
        # The reranker runs out of time for these: answered without a score.
        question(901, text="How many days of bereavement leave do staff get? [[stub:rerank_late]]"),
        unanswerable(902, text="Who won the works raffle? [[stub:rerank_late]]"),
        # Before any document took effect: nothing to pack.
        unanswerable(903, as_of="2001-01-01"),
    ]
    extra = [{**q, "evidence": []} if q["key"]["type"] == "refusal" else q for q in extra]
    extra[0]["evidence"] = json.loads(source.splitlines()[0])["evidence"]
    imported = await import_questions(reader, made, source + "\n" + lines(extra))
    assert imported["problems"] == []
    should_refuse = {
        b["question_id"]: b["key"]["type"] == "refusal"
        for b in (json.loads(line) for line in (source + "\n" + lines(extra)).splitlines())
    }

    first = await single_run(reader, programs, settings, db, made)
    base = await answers(reader, first)
    replay = await line_of(reader, made, first)
    assert (replay["line_now"], replay["lowest_line"], replay["data"]) == (None, None, "fixture")
    assert replay["questions"] == len(base) == len(should_refuse)
    assert replay["now"] == {"line": None, **counts(base, should_refuse)}
    for unscored in ("q-901", "q-902", "q-903"):
        assert base[unscored].score is None, unscored
    assert base["q-903"].refused
    assert replay["without_score"] == sum(a.score is None for a in base.values()) >= 3
    points = {p["question_id"]: p for p in replay["points"]}
    assert {q: (p["score"], p["right"]) for q, p in points.items()} == {
        q: (a.score, a.right) for q, a in base.items() if a.score is not None
    }
    assert all(p["should_refuse"] is should_refuse[q] for q, p in points.items())
    scores = sorted({a.score for a in base.values() if a.score is not None})
    assert len(scores) >= 4, scores
    assert [c["line"] for c in replay["lines"]] == [*scores, scores[-1] + 1]

    def replayed(t: int) -> dict[str, tuple[bool, bool, str | None]]:
        out: dict[str, tuple[bool, bool, str | None]] = {}
        for q, a in base.items():
            if a.score is not None and a.score < t and a.failed != "evidence_not_found":
                out[q] = (True, should_refuse[q], None)
            else:
                out[q] = (a.refused, a.right, a.failed)
        return out

    # A score that occurs, one between two scores, and one above them all.
    on_a_score = scores[len(scores) // 3]
    between = (scores[len(scores) // 2] + scores[len(scores) // 2 + 1]) // 2
    later: list[tuple[int, UUID]] = []
    for number, t in enumerate((on_a_score, between, scores[-1] + 1), start=4):
        release = await reader.release(made.org, number, manifest(threshold=t))
        await reader.switch(made.org, release)
        run_id = await single_run(reader, programs, settings, db, made)
        real = await answers(reader, run_id)
        later.append((t, run_id))

        differ = {
            q: (replayed(t)[q], (a.refused, a.right, a.failed))
            for q, a in real.items()
            if replayed(t)[q] != (a.refused, a.right, a.failed)
        }
        assert not differ, (t, differ)
        assert real.keys() == base.keys()
        # And the counts the screen is given for that line.
        chosen = next(c for c in replay["lines"] if c["line"] >= t)
        assert {k: chosen[k] for k in chosen if k != "line"} == counts(real, should_refuse), t
        assert any(a.refused and a.score is not None for a in real.values())

    # A run whose release already had a line judges no lower one, and agrees above it.
    t, run_id = later[0]
    with_line = await line_of(reader, made, run_id)
    assert (with_line["line_now"], with_line["lowest_line"]) == (t, t)
    real = await answers(reader, run_id)
    assert with_line["now"] == {"line": t, **counts(real, should_refuse)}
    assert min(c["line"] for c in with_line["lines"]) >= t
    assert with_line["lines"] == [c for c in replay["lines"] if c["line"] >= t]
    t_high, run_high = later[1]
    higher = next(c for c in with_line["lines"] if c["line"] >= t_high)
    assert {k: v for k, v in higher.items() if k != "line"} == counts(
        await answers(reader, run_high), should_refuse
    )


DOCS = [
    {
        "doc_id": "LEAVE",
        "title": "Leave",
        "version": 1,
        "effective_from": date(2020, 1, 1),
        "access": ["all-staff"],
        "text": "## Leave\nStaff get 18 weeks of parental leave.\n",
    },
    {
        "doc_id": "PAY",
        "title": "Secret pay bands",
        "version": 1,
        "effective_from": date(2020, 1, 1),
        "access": ["managers"],
        "text": "## Pay\nThe salary band for a manager starts at 90000 pounds.\n",
    },
]


async def test_a_reviewer_learns_nothing_of_questions_on_documents_they_cannot_open_stubbed_models(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await publish(reader, DOCS, live=ANSWERS, candidate={**ANSWERS, "keep": 4})
    org = made.org.tenant.org_id
    # The reviewer joins the staff, and not the managers.
    await reader.world.sql(
        "INSERT INTO group_members (org_id, group_id, user_id) "
        "SELECT org_id, group_id, :u FROM groups WHERE org_id = :o AND name = 'all-staff'",
        o=org,
        u=made.org.user("reviewer").user_id,
    )
    pay = {
        "key": {"type": "number", "value": "90000", "unit": None},
        "evidence": [{"doc_id": "PAY", "version": 1, "quote": "90000 pounds"}],
    }
    questions = [
        question(1),
        unanswerable(2),
        question(3, question_id="secret-1", text="Where does the manager salary band start?", asker_groups=["managers"], **pay),
        # Asked as staff, so its own answer read nothing secret, but its evidence is secret.
        question(4, question_id="secret-2", text="What is the lowest salary of a manager?", **pay),
    ]  # fmt: skip
    assert (await import_questions(reader, made, lines(questions)))["problems"] == []
    run_id = await single_run(reader, programs, settings, db, made)

    whole = await line_of(reader, made, run_id)
    assert (whole["questions"], whole["out_of_reach"]) == (4, 0)
    assert {p["question_id"] for p in whole["points"]} >= {"secret-1", "secret-2"}

    seen = await line_of(reader, made, run_id, "reviewer")
    assert (seen["questions"], seen["out_of_reach"]) == (2, 2)
    assert {p["question_id"] for p in seen["points"]} == {"q-001", "q-002"}
    assert sum(seen["now"][k] for k in ("right", "wrong_shown", "wrongly_refused", "failed")) == 2
    visible = {p["score"] for p in seen["points"]}
    assert {c["line"] for c in seen["lines"]} == visible | {max(visible) + 1}
    hidden = await reader.world.sql(
        "SELECT trace_id FROM question_results WHERE run_id = :r AND question_id LIKE 'secret%'", r=run_id
    )
    said = json.dumps(seen)
    assert "secret" not in said.lower()
    assert not [str(t.trace_id) for t in hidden if str(t.trace_id) in said]

    # An answer that read a document the reviewer can't open takes its question with it.
    await reader.world.sql(
        "UPDATE traces SET documents = documents || (SELECT document_id FROM documents WHERE org_id = :o AND external_id = 'PAY') "
        "WHERE run_id = :r AND question_id = 'q-001'",
        o=org,
        r=run_id,
    )
    after = await line_of(reader, made, run_id, "reviewer")
    assert {p["question_id"] for p in after["points"]} == {"q-002"}
    # Gone altogether, and not left behind as a question that looks as if it had no score.
    counted = sum(v for k, v in after["now"].items() if k != "line")
    assert (after["questions"], after["out_of_reach"], after["without_score"], counted) == (1, 3, 0, 1)


async def test_only_a_finished_dev_run_of_one_release_can_be_tuned_on_stubbed_models(
    reader: Publisher, programs: Stack, settings: Settings, db: Database
) -> None:
    made = await publish(reader, DOCS, live=ANSWERS, candidate={**ANSWERS, "keep": 4})
    assert (await import_questions(reader, made, lines([question(1), unanswerable(2)])))["problems"] == []
    run_id = await single_run(reader, programs, settings, db, made)
    url = f"{made.base}/runs/{run_id}/refusal-line"
    owner = await reader.api.headers(made.org.user("domain_owner"))

    async def status(path: str, headers: dict[str, str]) -> tuple[int, str]:
        reply = await reader.api.call("GET", path, headers)
        return reply.status_code, reply.json().get("error", {}).get("code", "")

    assert await status(url, owner) == (200, "")
    for column, value in (("kind", "comparison"), ("state", "incomplete"), ("state", "running"),
                          ("test_set", "sealed"), ("test_set", "regression")):  # fmt: skip
        before = await reader.world.scalar(f"SELECT {column} FROM eval_runs WHERE run_id = :r", r=run_id)  # noqa: S608
        await reader.world.sql(f"UPDATE eval_runs SET {column} = :v WHERE run_id = :r", v=value, r=run_id)  # noqa: S608
        assert await status(url, owner) == (409, "not_for_tuning"), (column, value)
        await reader.world.sql(f"UPDATE eval_runs SET {column} = :v WHERE run_id = :r", v=before, r=run_id)  # noqa: S608

    assert (await status(f"{made.base}/runs/{uuid7()}/refusal-line", owner))[0] == 404
    assert (await status(url, await reader.api.headers(made.org.user("member"))))[0] == 403
    assert (await status(url, {}))[0] == 401
    admin = await reader.world.user(None)
    assert (await status(url, await reader.api.headers(admin)))[0] == 404
    other = await reader.organisation()
    assert (await status(url, await reader.api.headers(other.user("org_admin"))))[0] == 404

    # The reply names the release the run asked.
    body = await line_of(reader, made, run_id)
    assert (body["release"]["number"], body["run_id"]) == (2, str(run_id))
