"""Reading answers, traces, dashboards and runs. Traces are written by the real gateway; only the
model is the model layer's stub (stubbed models)."""

import base64
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote
from uuid import UUID, uuid7

import pytest
from jsonschema import Draft202012Validator
from pelorant_platform.core.settings import REPO_ROOT
from pelorant_platform.files.store import ObjectStore
from pelorant_platform.reads import analytics, compare, overview
from pelorant_platform.reads.why import sentences

from tests.reads_copies import copy, record_of, score
from tests.reads_stack import Organisation, Publisher, manifest

LEAVE = "How many weeks of parental leave do staff get?"
RECORDS = json.loads((REPO_ROOT / "contracts" / "records.schema.json").read_text())


async def get(reader: Publisher, org: Organisation, path: str, role: str = "org_admin") -> Any:
    headers = await reader.api.headers(org.user(role))
    reply = await reader.api.call("GET", org.base + path, headers)
    assert reply.status_code == 200, f"{path}: {reply.status_code} {reply.text}"
    return reply.json()


def valid(shape: str, value: object) -> None:
    Draft202012Validator({"$ref": f"#/$defs/{shape}", "$defs": RECORDS["$defs"]}).validate(value)


async def test_a_trace_is_shown_as_stored_with_its_texts_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    trace_id = await reader.ask(org, "member", LEAVE)
    view = await get(reader, org, f"/traces/{trace_id}")
    stored = await record_of(reader.world, trace_id)

    assert view["record"] == stored
    assert view["question"] == LEAVE
    assert view["answer"].startswith("Stub answer ")
    assert "<<passage 1 " in view["prompt"]
    assert view["asked_by"] == "Test person"
    assert view["release"] == {"release_id": org.release_id, "number": 1, "live_now": True}
    leave = org.documents["Leave"]
    assert view["passages"][leave.chunk_id] == {"text": leave.text, "title": "Leave", "context": ""}
    assert set(view["passages"]) == {p["chunk_id"] for p in stored["passages"]}
    # Times add up to the total the record holds, with nothing invented for the gaps.
    timed = {t["stage"]: (t["start_us"], t["duration_us"]) for t in view["time"]}
    assert timed == {s["name"]: (s["start_us"], s["duration_us"]) for s in stored["stages"]}
    assert sum(t["charged_us"] for t in view["time"]) + view["unexplained_us"] == stored["total_us"]
    assert (view["question_marking"], view["usual"], view["experiments"], view["parent"]) == (
        None,
        None,
        [],
        None,
    )
    assert {w["code"] for w in view["why"]} == {w["code"] for w in stored["why"]}
    assert all(w["sentence"] != w["code"] for w in view["why"])


async def test_waiting_is_what_the_record_says_and_unknown_is_null_stubbed_models(
    reader: Publisher,
) -> None:
    org = await reader.organisation()
    seed = await reader.ask(org, "member", LEAVE)

    def waited(record: dict[str, Any]) -> None:
        for stage in record["stages"]:
            stage.pop("waiting_us", None)
        first, second = record["stages"][:2]
        first["waiting_us"] = 0
        second["waiting_us"] = second["duration_us"]

    trace_id = await copy(reader.world, seed, waited)
    stored = {s["name"]: s for s in (await record_of(reader.world, trace_id))["stages"]}
    times = (await get(reader, org, f"/traces/{trace_id}"))["time"]
    assert {t["stage"]: t["waiting_us"] for t in times} == {
        name: stage.get("waiting_us") for name, stage in stored.items()
    }
    found = [t["waiting_us"] for t in times]
    assert 0 in found
    assert None in found


async def test_a_refusal_says_the_score_and_the_line_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    strict = await reader.release(org, 2, manifest(threshold=900_000))
    await reader.switch(org, strict)
    trace_id = await reader.ask(org, "member", "How many weeks of holiday do contractors get abroad?")
    await score(reader.world, trace_id)
    view = await get(reader, org, f"/traces/{trace_id}")
    [row] = (await get(reader, org, "/answers"))["items"]
    best = max(p["rerank_score"] for p in view["record"]["passages"] if p["prompt_position"])

    assert (row["outcome"], row["best_score"], row["release"]["number"]) == ("refused", best, 2)
    assert view["why"][0] == {
        "code": "refused_low_score",
        "sentence": f"Refused, because the best passage scored {best / 1e6:.3f} and this release needs 0.900.",
    }


def test_an_unknown_why_code_or_a_missing_value_shows_the_code() -> None:
    found = sentences(
        [{"code": "brand_new", "values": {}}, {"code": "cut_for_space", "values": {}}, {"code": "answered", "values": {"cited": 1, "packed": 2}}]
    )  # fmt: skip
    assert [(s.code, s.sentence) for s in found] == [
        ("answered", "Answered from 1 of the 2 passages it was given."),
        ("cut_for_space", "cut_for_space"),
        ("brand_new", "brand_new"),
    ]


async def test_a_text_that_is_gone_or_has_changed_is_null_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    trace_id = await reader.ask(org, "member", LEAVE)
    record = await record_of(reader.world, trace_id)
    store = ObjectStore(reader.stack.settings)
    for reference in (record["question_ref"], record["answer"]["text_ref"]):
        store.client.delete_object(Bucket=store.bucket, Key=f"org/{org.tenant.org_id}/artifact/{reference}")
    leave = org.documents["Leave"]
    await reader.world.sql("UPDATE chunks SET text = 'Twelve weeks.' WHERE chunk_id = :c", c=leave.chunk_id)

    view = await get(reader, org, f"/traces/{trace_id}")
    assert (view["question"], view["answer"]) == (None, None)
    # The answer was given other words than the passage holds now, so none are shown as its words.
    assert view["passages"][leave.chunk_id] == {"text": None, "title": "Leave", "context": ""}
    [row] = (await get(reader, org, "/answers"))["items"]
    assert (row["question"], row["lead"]) == (None, None)


async def test_the_list_filters_sorts_and_pages_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    seed = await reader.ask(org, "member", LEAVE)
    await score(reader.world, seed)
    now = datetime.now(UTC)
    slow = await copy(reader.world, seed, at=now - timedelta(hours=1), total_us=9_000_000)
    dear = await copy(reader.world, seed, at=now - timedelta(hours=2), cost_nano=5_000, degraded=["rerank"])
    failed = await copy(reader.world, seed, at=now - timedelta(days=3), outcome="error", complete=False)

    def unscored(record: dict[str, Any]) -> None:
        for passage in record["passages"]:
            passage["rerank_score"] = None

    blank = await copy(
        reader.world, seed, unscored, at=now - timedelta(days=4), kind="eval", run_id=str(uuid7())
    )
    everything = [seed, slow, dear, failed, blank]

    def cut(record: dict[str, Any]) -> None:
        # The best passage didn't fit the prompt, so its score is not the one the refusal check read.
        first, second = record["passages"]
        first |= {"prompt_position": None, "fate": "over_budget", "rerank_score": 1_000_000}
        second["rerank_score"] = 5

    crowded = await copy(reader.world, seed, cut, at=now - timedelta(days=5))
    everything.append(crowded)

    def purge(record: dict[str, Any]) -> None:
        record["amended"] = [
            {"at": record["started_at"], "reason": "document_deleted", "removed": "text_purged"}
        ]

    purged = await copy(reader.world, seed, purge, at=now - timedelta(days=6))
    everything.append(purged)

    async def ids(query: str) -> list[str]:
        page = await get(reader, org, f"/answers?{query}")
        return [r["trace_id"] for r in page["items"]]

    stored = await record_of(reader.world, seed)
    blank_record = await record_of(reader.world, blank)
    assert await ids("") == everything
    for query, wanted in (
        ("outcome=error", [failed]),
        ("outcome=broken", [failed]),
        ("outcome=broken&kind=eval", []),
        ("kind=eval", [blank]),
        ("role=live", everything),
        ("role=candidate", []),
        (f"release={org.release_id}", everything),
        ("release=none", []),
        ("degraded=true", [dear]),
        ("complete=false", [failed]),
        (f"document={org.documents['Leave'].document_id}", everything),
        (f"document={org.documents['Salary bands'].document_id}", []),
        (f"run={blank_record['run_id']}", [blank]),
        (f"session={stored['session_id']}", everything),
        (f"from={quote((now - timedelta(days=1)).isoformat())}", [seed, slow, dear]),
        (f"to={quote((now - timedelta(days=1)).isoformat())}", [failed, blank, crowded, purged]),
        ("slower_than_ms=8000", [slow]),
        ("costlier_than_nano=4999", [dear]),
        ("why=top_source", everything),
        ("why=hidden_by_access", []),
    ):
        assert await ids(query) == wanted, query
    stage = (await get(reader, org, "/answers"))["items"][0]["slowest_stage"]
    assert await ids(f"stage={stage}") == everything

    for sort, top in (("slowest", slow), ("costliest", dear)):
        assert (await ids(f"sort={sort}"))[0] == top
    rows = (await get(reader, org, "/answers"))["items"]
    assert [r["trace_id"] for r in rows if r["text_purged"]] == [purged]
    by_score = await ids("sort=lowest_score")
    assert (by_score[0], by_score[-1]) == (crowded, blank)
    listed = {r["trace_id"]: r["best_score"] for r in (await get(reader, org, "/answers"))["items"]}
    assert (listed[crowded], listed[blank]) == (5, None)
    # The column is what is read: a record that says otherwise changes nothing.
    await reader.world.sql("UPDATE traces SET best_score = -7 WHERE trace_id = :t", t=slow)
    assert (await ids("sort=lowest_score"))[0] == slow
    assert {r["trace_id"]: r["best_score"] for r in (await get(reader, org, "/answers"))["items"]}[slow] == -7
    await score(reader.world, slow)
    # Page by page, every sort gives each answer once and in the order of one long page.
    for sort in ("newest", "slowest", "costliest", "lowest_score"):
        seen: list[str] = []
        cursor = ""
        while True:
            page = await get(reader, org, f"/answers?sort={sort}&limit=2{cursor}")
            assert page["total"] == 7
            seen += [r["trace_id"] for r in page["items"]]
            if page["next_cursor"] is None:
                break
            cursor = f"&cursor={page['next_cursor']}"
        assert seen == await ids(f"sort={sort}"), sort

    headers = await reader.api.headers(org.user("org_admin"))
    first = (await get(reader, org, "/answers?limit=2"))["next_cursor"]
    # Past what the column holds: an empty page, not a failed query.
    past = base64.urlsafe_b64encode(json.dumps(["lowest_score", 2**40, str(uuid7())]).encode()).decode()
    assert (await get(reader, org, f"/answers?sort=lowest_score&cursor={past}"))["items"] == []
    huge = base64.urlsafe_b64encode(json.dumps(["slowest", 10**30, str(uuid7())]).encode()).decode()
    for query in (
        f"sort=slowest&cursor={first}",
        "cursor=nonsense",
        f"sort=slowest&cursor={huge}",
        "lost=nowhere",
        "limit=201",
        "sort=oldest",
    ):
        reply = await reader.api.call("GET", f"{org.base}/answers?{query}", headers)
        assert reply.status_code == 422, query


async def test_the_search_reads_texts_and_says_how_many_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    leave = await reader.ask(org, "member", LEAVE)
    travel = await reader.ask(org, "member", "When are Travel costs paid back?")

    # Only the second question holds these words, and the case doesn't matter.
    page = await get(reader, org, "/answers?q=COSTS+paid+BACK")
    assert [r["trace_id"] for r in page["items"]] == [travel]
    assert (page["searched"], page["total"], page["next_cursor"]) == (2, 1, None)
    page = await get(reader, org, f"/answers?q={quote('weeks of parental')}&limit=1")
    assert leave in [r["trace_id"] for r in page["items"]] or page["next_cursor"]
    assert page["searched"] == 2
    everything = await get(reader, org, "/answers?q=a&limit=1")
    second = await get(reader, org, f"/answers?q=a&limit=1&cursor={everything['next_cursor']}")
    assert [everything["items"][0]["trace_id"], second["items"][0]["trace_id"]] == [travel, leave]
    assert second["next_cursor"] is None
    assert (await get(reader, org, "/answers?q=zebra"))["total"] == 0


async def test_usual_marking_experiments_and_parent_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    seed = await reader.ask(org, "member", LEAVE)
    before = datetime.now(UTC) - timedelta(days=1)
    for i in range(1, 30):
        await copy(reader.world, seed, at=before, total_us=i * 1_000_000, cost_nano=i * 10)
    # Another release's answers say nothing about what is usual for this one.
    other = await reader.release(org, 2, manifest(threshold=1))

    def by_other(record: dict[str, Any]) -> None:
        record["used"]["release_id"] = other

    await copy(reader.world, seed, by_other, at=before, total_us=1)
    last = await copy(reader.world, seed, at=datetime.now(UTC))
    assert (await get(reader, org, f"/traces/{seed}"))["usual"] is None
    usual = (await get(reader, org, f"/traces/{last}"))["usual"]
    # The seed and 29 copies came before. The median of the copies and one far faster answer is 14.5 s.
    assert usual["answers"] == 30
    assert usual["total_us"]["p50"] == pytest.approx(14_500_000)
    scored = max(
        p["rerank_score"]
        for p in (await record_of(reader.world, seed))["passages"]
        if p["prompt_position"] is not None
    )
    assert usual["best_score"] == {"p50": scored, "p95": scored}
    assert usual["stages"]["auth"]["p50"] == pytest.approx(
        next(s["duration_us"] for s in (await record_of(reader.world, seed))["stages"] if s["name"] == "auth")
    )
    # A reviewer sees only some answers, so is told no typical rather than a partial one.
    assert (await get(reader, org, f"/traces/{last}", "reviewer"))["usual"] is None

    body = {"text": LEAVE, "key": {"type": "number", "value": "18", "unit": None}}
    await reader.world.sql(
        "INSERT INTO test_questions (org_id, domain_id, question_id, set_name, unit_id, body, origin, documents) "
        "VALUES (:o, :d, 'hr-dev-0001', 'dev', 'u1', CAST(:b AS jsonb), 'generated', :docs)",
        o=org.tenant.org_id,
        d=org.tenant.domain,
        b=json.dumps(body),
        docs=[org.documents["Leave"].document_id],
    )
    asked = await copy(reader.world, seed, question_id="hr-dev-0001", kind="eval")
    marking = (await get(reader, org, f"/traces/{asked}"))["question_marking"]
    assert (marking["question_id"], marking["expected"], marking["lost_at"]) == ("hr-dev-0001", "18", None)
    assert marking["should_refuse"] is False
    assert marking["verdict"] in ("right", "wrong", "unclear")

    # Where the run says it was lost.
    run_id = uuid7()
    await reader.world.sql(
        "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, test_set, test_set_version, record) "
        "VALUES (:o, :r, :d, 'single', 'complete', 'dev', '1', '{}')",
        o=org.tenant.org_id,
        r=run_id,
        d=org.tenant.domain,
    )
    lost = await copy(reader.world, seed, question_id="hr-dev-0001", kind="eval", run_id=str(run_id))
    await reader.world.sql(
        "INSERT INTO question_results (org_id, run_id, question_id, release_role, unit_id, unit_order, trace_id, "
        "scores, groups, lost_at) VALUES (:o, :r, 'hr-dev-0001', 'live', 'u1', 0, :t, '{}', '{}', 'reranking')",
        o=org.tenant.org_id,
        r=run_id,
        t=lost,
    )
    assert (await get(reader, org, f"/traces/{lost}"))["question_marking"]["lost_at"] == "reranking"
    for role in ("org_admin", "reviewer"):
        found = await get(reader, org, "/answers?lost=reranking", role)
        assert ([r["trace_id"] for r in found["items"]], found["total"]) == ([lost], 1), role
    assert (await get(reader, org, "/answers?lost=packing"))["total"] == 0
    headers = await reader.api.headers(org.user("member"))
    assert (await reader.api.call("GET", f"{org.base}/answers?lost=reranking", headers)).status_code == 403
    # A question drawn on a document the reader can't open doesn't say where its evidence went.
    await reader.world.sql(
        "UPDATE test_questions SET documents = :docs WHERE org_id = :o AND question_id = 'hr-dev-0001'",
        o=org.tenant.org_id,
        docs=[org.documents["Salary bands"].document_id],
    )
    assert (await get(reader, org, "/answers?lost=reranking", "reviewer"))["total"] == 0
    assert (await get(reader, org, f"/traces/{lost}", "reviewer"))["question_marking"] is None
    assert (await get(reader, org, "/answers?lost=reranking"))["total"] == 1

    changed = [{"what": "threshold", "detail": "0.3 to 0.9"}]
    experiment = await copy(
        reader.world, seed, kind="experiment", parent_trace_id=seed, outcome="refused",
        experiment={"changed": changed, "seed": 1},
    )  # fmt: skip
    parent = await get(reader, org, f"/traces/{seed}")
    assert parent["experiments"] == [
        {"trace_id": experiment, "changed": "threshold: 0.3 to 0.9", "outcome": "refused"}
    ]
    assert (await get(reader, org, f"/traces/{experiment}"))["parent"] == seed


async def test_two_releases_differ_first_in_the_release_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    first = await reader.ask(org, "member", LEAVE)
    small = await reader.release(org, 2, manifest(budget=12, keep=7))
    await reader.switch(org, small)
    second = await reader.ask(org, "member", LEAVE)

    found = await get(reader, org, f"/traces/{first}/compare?with={second}")
    assert found["keep"] == {"a": 8, "b": 7}
    assert found["same_question"] is True
    assert found["first_difference"] == {
        "stage": "release",
        "sentence": "Different releases answered: release 1 and release 2.",
    }
    assert {"path": "token_budget", "before": "1000", "after": "12"} in found["settings"]
    assert (found["a"]["trace_id"], found["b"]["trace_id"]) == (first, second)
    stages = {s["stage"]: s for s in found["stages"]}
    assert stages["pack"]["same"] is False
    assert stages["auth"]["same"] is True
    fates = {p["b"]["fate"] for p in found["passages"] if p["b"]}
    assert "over_budget" in fates
    assert found["passages"][0]["title"] == "Leave"

    # The date and the question are named before anything they changed.
    dated = await reader.ask(org, "member", LEAVE, as_of="2024-03-01")
    found = await get(reader, org, f"/traces/{first}/compare?with={dated}")
    today = (await record_of(reader.world, first))["as_of"]
    assert found["first_difference"] == {
        "stage": "date",
        "sentence": f"They were asked as of different dates: {today} and 2024-03-01.",
    }
    other = await reader.ask(org, "member", "When are travel costs paid back?", as_of="2024-03-01")
    found = await get(reader, org, f"/traces/{first}/compare?with={other}")
    assert (found["same_question"], found["first_difference"]["stage"]) == (False, "question")

    same = await get(reader, org, f"/traces/{first}/compare?with={first}")
    assert same["first_difference"] is None
    assert all(s["same"] for s in same["stages"])
    assert same["settings"] == []


def _set(path: str, value: object) -> Any:
    def change(record: dict[str, Any]) -> None:
        *way, last = path.split(".")
        target: Any = record
        for step in way:
            if step.startswith("stage:"):
                target = next(s for s in target if s["name"] == step.removeprefix("stage:"))
            elif step.startswith("code:"):
                target = next(s for s in target if s["code"] == step.removeprefix("code:"))
            else:
                target = target[int(step)] if step.isdigit() else target[step]
        target[last] = value

    return change


async def test_each_stage_is_named_when_it_is_the_first_to_differ_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    trace_id = await reader.ask(org, "member", LEAVE)
    record = await record_of(reader.world, trace_id)
    changes = [
        ("question", _set("question_ref", "2" * 64)),
        ("date", _set("as_of", "2019-01-01")),
        ("release", _set("used.release_id", "f" * 64)),
        ("access", _set("access.access_hash", "0" * 64)),
        ("access", _set("access.tombstone_version", 9)),
        ("search", _set("passages.0.dense_rank", 7)),
        ("search", _set("stages.stage:dense.status", "failed")),
        ("reranking", _set("passages.0.rerank_score", 1)),
        ("reranking", _set("stages.stage:rerank.status", "timed_out")),
        ("packing", _set("passages.0.prompt_position", None)),
        ("refusal check", _set("decisions.code:answer_or_refuse.line", 999_999)),
        ("answer", _set("outcome", "refused")),
        ("answer", _set("answer.text_ref", "1" * 64)),
    ]
    for stage, change in changes:
        other = json.loads(json.dumps(record))
        change(other)
        # The answer differs too, but the earlier stage is the one to name.
        if stage != "answer":
            other["outcome"] = "error"
        found = compare.first_difference(record, other, str)
        assert found is not None
        assert found.stage == stage, found.sentence
    assert compare.first_difference(record, record, str) is None
    # A question whose text was removed can't be said to be the same, even against itself.
    purged = record | {"question_ref": ""}
    found = compare.first_difference(purged, purged, str)
    assert found is not None
    assert found.stage == "question"
    assert "no longer stored" in found.sentence
    # A date is named even when the passages differ too.
    dated = json.loads(json.dumps(record))
    for change in (_set("as_of", "2019-01-01"), _set("passages.0.dense_rank", 7)):
        change(dated)
    found = compare.first_difference(record, dated, str)
    assert found is not None
    assert found.stage == "date"
    # With every later difference present as well, the earliest one is still the one named.
    piled = json.loads(json.dumps(record))
    for stage, change in reversed(changes):
        change(piled)
        found = compare.first_difference(record, piled, str)
        assert found is not None
        assert found.stage == stage, found.sentence


async def test_the_export_holds_the_record_and_texts_and_is_audited_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    trace_id = await reader.ask(org, "member", LEAVE)
    headers = await reader.api.headers(org.user("domain_owner"))
    reply = await reader.api.call("GET", f"{org.base}/traces/{trace_id}/export", headers)
    assert reply.status_code == 200, reply.text
    assert reply.headers["content-disposition"] == f'attachment; filename="trace-{trace_id}.json"'
    body = reply.json()
    assert body["record"] == await record_of(reader.world, trace_id)
    assert body["question"] == LEAVE
    assert body["passages"][org.documents["Leave"].chunk_id]["text"] == org.documents["Leave"].text
    assert body["why"]
    [entry] = await reader.world.sql(
        "SELECT actor_id, object_id FROM audit_log WHERE org_id = :o AND action = 'trace.export'",
        o=org.tenant.org_id,
    )
    assert (entry.actor_id, entry.object_id) == (org.user("domain_owner").user_id, trace_id)


async def test_analytics_count_what_is_stored_stubbed_models(
    reader: Publisher, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await reader.organisation()
    seed = await reader.ask(org, "member", LEAVE)
    # Ten days back, so the trace asked just now is never inside the window.
    end = (datetime.now(UTC) - timedelta(days=10)).replace(minute=30, second=0, microsecond=0)
    ids = [
        await copy(reader.world, seed, at=end - timedelta(hours=h), total_us=ms * 1000, outcome=outcome)
        for h, ms, outcome in (
            (1, 100, "answered"),
            (1, 200, "answered"),
            (1, 300, "error"),
            (3, 4000, "refused"),
        )
    ]
    await copy(reader.world, seed, at=end - timedelta(hours=2), kind="experiment", total_us=99_000_000)
    await reader.world.sql(
        "INSERT INTO traffic_history (org_id, domain_id, change_id, at, change, before, after) VALUES "
        "(:o, :d, :c, :at, 'promote', '{}', CAST(:after AS jsonb))",
        o=org.tenant.org_id,
        d=org.tenant.domain,
        c=uuid7(),
        at=end - timedelta(hours=2),
        after=json.dumps({"live_release": org.release_id}),
    )
    start = end - timedelta(hours=4)
    window = f"from={quote(start.isoformat())}&to={quote((end - timedelta(minutes=45)).isoformat())}&by=hour"

    found = await get(reader, org, f"/analytics?metric=time.total&{window}")
    [total] = found["total"]
    assert (found["read"], found["matched"], total["samples"], found["unit"], found["better"]) == (
        4,
        4,
        4,
        "ms",
        "lower",
    )
    assert total["values"]["p50"] == pytest.approx(250)
    assert total["trace_ids"][0] == ids[3]
    assert [len(p["rows"]) for p in found["points"]] == [1] * len(found["points"])
    assert [p["rows"][0]["samples"] for p in found["points"] if p["rows"][0]["samples"]] == [1, 3]
    # An empty hour is null, never zero.
    assert any(p["rows"][0]["values"]["p50"] is None for p in found["points"])
    assert [r["number"] for r in found["releases"]] == [1]
    assert sum(b["count"] for b in found["histogram"]["bars"]) == 4

    errors = await get(reader, org, f"/analytics?metric=outcome.error&{window}")
    assert errors["total"][0]["values"] == {"share": 0.25}
    assert errors["total"][0]["trace_ids"] == [ids[2]]
    assert errors["histogram"] is None
    stages = await get(reader, org, f"/analytics?metric=time.stage&{window}")
    assert "rerank" in [r["stage"] for r in stages["total"]]
    for metric in (
        "cost.answer",
        "tokens.input",
        "rerank.changed_prompt",
        "cache.hit",
        "time.gateway",
        "check.unclear",
    ):
        assert (await get(reader, org, f"/analytics?metric={metric}&{window}"))["total"], metric
    tokens = await get(reader, org, f"/analytics?metric=tokens.input&{window}")
    stored = await record_of(reader.world, ids[0])
    assert tokens["total"][0]["values"]["sum"] == 4 * sum(c["input_tokens"] for c in stored["calls"])
    assert (await get(reader, org, f"/analytics?metric=time.total&{window}&kind=experiment"))["matched"] == 1
    assert (await get(reader, org, f"/analytics?metric=time.total&{window}&role=candidate"))["matched"] == 0

    monkeypatch.setattr(analytics, "READ_LIMIT", 2)
    cut = await get(reader, org, f"/analytics?metric=traffic.questions&{window}")
    assert (cut["read"], cut["matched"]) == (2, 4)
    # The range shown starts at the oldest answer read, so no earlier hour looks idle.
    assert datetime.fromisoformat(cut["from"]) == end - timedelta(hours=1)
    assert cut["total"][0]["values"] == {"sum": 2}

    headers = await reader.api.headers(org.user("org_admin"))
    for query in (
        "metric=nonsense",
        "metric=time.total&from=2026-01-01T00:00:00Z&by=hour",
        "metric=time.total&from=2026-01-02",
    ):
        reply = await reader.api.call("GET", f"{org.base}/analytics?{query}", headers)
        assert reply.status_code == 422, query


async def test_the_overview_names_what_needs_doing_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    seed = await reader.ask(org, "member", LEAVE)
    url = f"/organisations/{org.tenant.org_id}/overview"

    async def domains() -> dict[str, Any]:
        headers = await reader.api.headers(org.user("org_admin"))
        reply = await reader.api.call("GET", url, headers)
        assert reply.status_code == 200, reply.text
        return {d["domain_id"]: d for d in reply.json()}

    found = await domains()
    mine = found[str(org.tenant.domain)]
    assert mine["live"] == {"release_id": org.release_id, "number": 1}
    assert (mine["documents"], mine["documents_with_problems"]) == (3, 0)
    assert mine["last_7_days"] == {
        "questions": 1,
        "answered": 1,
        "refused": 0,
        "incomplete": 0,
        "failed": 0,
        "incomplete_traces": 0,
    }
    assert mine["needs"] == []
    empty = found[str(org.tenant.other_domain)]
    assert [n["code"] for n in empty["needs"]] == ["no_documents", "no_release"]
    # The domain that needs something comes first.
    assert next(iter(found)) == str(org.tenant.other_domain)

    for _ in range(5):
        await copy(reader.world, seed, outcome="error", complete=False)
    await copy(reader.world, seed, why=[{"code": "hidden_by_access", "values": {"count": 1}}])
    added = await reader.document(org, "Parking", "Parking is free on Fridays.", org.staff)
    await reader.release(org, 2, manifest(threshold=overview.UNTUNED))
    await reader.world.sql(
        "INSERT INTO traffic_history (org_id, domain_id, change_id, change, before, after, reason) VALUES "
        "(:o, :d, :c, 'promote', '{}', CAST(:after AS jsonb), 'in a hurry')",
        o=org.tenant.org_id,
        d=org.tenant.domain,
        c=uuid7(),
        after=json.dumps({"live_release": org.release_id}),
    )
    await reader.world.sql(
        "INSERT INTO parsed_versions (org_id, document_id, version, parser, text_ref, pages, words, problems) "
        "VALUES (:o, :doc, '1', 'fixture', 'x', 1, 1, CAST(:p AS jsonb))",
        o=org.tenant.org_id,
        doc=added.document_id,
        p=json.dumps([{"code": "empty_page", "page": 1, "span": None, "detail": ""}]),
    )
    mine = (await domains())[str(org.tenant.domain)]
    needs = {n["code"]: (n["count"], n["subject"]) for n in mine["needs"]}
    assert list(needs) == [
        "access_alerts", "failures_rising", "incomplete_traces", "release_ready_to_promote",
        "content_newer_than_release", "not_gated",
    ]  # fmt: skip
    assert needs["failures_rising"] == (5, None)
    assert needs["release_ready_to_promote"] == (None, "2")
    assert needs["content_newer_than_release"] == (1, None)
    assert mine["documents_with_problems"] == 1

    # Five failures among 250 questions are 2% and still a rise. Among 251 they are not.
    more = (
        "INSERT INTO traces (org_id, trace_id, domain_id, user_id, kind, traffic, role, release_id, started_at, "
        "outcome, complete, degraded, total_us, cost_nano, record) SELECT org_id, uuidv7(), domain_id, user_id, "
        "kind, traffic, role, release_id, now(), 'answered', true, false, total_us, cost_nano, record "
        "FROM traces, generate_series(1, :n) WHERE trace_id = :seed"
    )
    for added_now, rising in ((243, True), (1, False)):
        await reader.world.sql(more, n=added_now, seed=UUID(seed))
        mine = (await domains())[str(org.tenant.domain)]
        assert ("failures_rising" in {n["code"] for n in mine["needs"]}) is rising, mine["last_7_days"]


async def test_runs_show_their_report_and_questions_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    seed = await reader.ask(org, "member", LEAVE)
    report = json.loads((REPO_ROOT / "web" / "fixtures" / "report" / "ready.json").read_text())
    run_id, ids = uuid7(), {"o": org.tenant.org_id, "d": org.tenant.domain}
    await reader.world.sql(
        "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, live_release, candidate_release, test_set, "
        "test_set_version, record, config, report) VALUES (:o, :r, :d, 'comparison', 'complete', :live, NULL, "
        "'HR dev', '1', CAST(:record AS jsonb), CAST(:config AS jsonb), CAST(:report AS jsonb))",
        **ids,
        r=run_id,
        live=org.release_id,
        record=json.dumps(report["run"]),
        config=json.dumps(report["config"]),
        report=json.dumps(report),
    )
    await reader.world.sql(
        "INSERT INTO gate_decisions (org_id, decision_id, run_id, look, decision, record) "
        "VALUES (:o, :i, :r, :look, 'promote', CAST(:record AS jsonb))",
        o=org.tenant.org_id,
        i=uuid7(),
        r=run_id,
        look=report["decision"]["look"],
        record=json.dumps(report["decision"]),
    )
    [row] = await get(reader, org, "/runs")
    overall = next(r for r in report["rows"] if r["group"] == "all")
    assert (row["decision"], row["stage"], row["data"]) == ("promote", "comparison", "fixture")
    assert (row["change"], row["lower"], row["upper"]) == (
        overall["change"],
        overall["lower"],
        overall["upper"],
    )
    assert (row["units"], row["max_units"]) == (report["decision"]["units"], report["config"]["max_units"])
    assert row["worst_group"]["change"] == min(r["change"] for r in report["rows"] if r["group"] != "all")
    assert (row["live"]["number"], row["candidate"]) == (1, None)
    assert await get(reader, org, f"/runs/{run_id}") == report
    assert report["decision"]["reasons"]
    assert row["reasons"] == report["decision"]["reasons"]

    # Four questions: one the candidate broke, one it fixed, one right in both, one with one side only.
    answered = {
        "live": await copy(reader.world, seed, kind="eval"),
        "candidate": await copy(reader.world, seed, kind="eval"),
    }
    weeks = {"type": "number", "value": "18", "unit": "week"}
    refusal = {"type": "refusal", "reason": "not_in_sources"}
    for n, (live, candidate) in enumerate(((0, 1), (1, 0), (1, 1), (1, None))):
        await reader.world.sql(
            "INSERT INTO test_questions (org_id, domain_id, question_id, set_name, unit_id, body, origin) "
            "VALUES (:o, :d, :q, 'dev', :q, CAST(:b AS jsonb), 'generated')",
            **ids,
            q=f"q{n}",
            b=json.dumps({"text": f"Question {n}", "key": refusal if n == 3 else weeks}),
        )
        for role, correct in (("live", live), ("candidate", candidate)):
            if correct is not None:
                await reader.world.sql(
                    "INSERT INTO question_results (org_id, run_id, question_id, release_role, unit_id, unit_order, "
                    "trace_id, scores, groups) VALUES (:o, :r, :q, :role, :q, :n, :t, CAST(:s AS jsonb), :g)",
                    o=org.tenant.org_id,
                    r=run_id,
                    q=f"q{n}",
                    role=role,
                    n=n,
                    t=answered[role],
                    s=json.dumps({"answer.correct": correct}),
                    g=["lookup"] if n < 2 else [],
                )
    for question, role, where in (("q1", "candidate", "packing"), ("q0", "live", "retrieval")):
        await reader.world.sql(
            "UPDATE question_results SET lost_at = :w WHERE run_id = :r AND question_id = :q AND release_role = :role",
            w=where,
            r=run_id,
            q=question,
            role=role,
        )
    found = await get(reader, org, f"/runs/{run_id}/questions")
    valid("report_questions", found)
    assert "next_cursor" not in found
    # What cost the candidate the answer; a loss on the live side is not the candidate's.
    assert [q["lost_at"] for q in found["items"]] == ["packing", None, None, None]
    lost = await get(reader, org, f"/runs/{run_id}/questions?lost=packing")
    assert ([q["question_id"] for q in lost["items"]], lost["total"]) == (["q1"], 1)
    assert (await get(reader, org, f"/runs/{run_id}/questions?lost=retrieval"))["items"] == []
    paged: list[str] = []
    cursor = ""
    for _ in range(4):
        page = await get(reader, org, f"/runs/{run_id}/questions?limit=2{cursor}")
        valid("report_questions", page)
        paged += [q["question_id"] for q in page["items"]]
        if "next_cursor" not in page:
            break
        cursor = f"&cursor={page['next_cursor']}"
    assert paged == ["q1", "q0", "q2", "q3"]
    assert [(q["question_id"], q["change"]) for q in found["items"]] == [
        ("q1", "introduced"), ("q0", "fixed"), ("q2", "still_right"), ("q3", "not_compared"),
    ]  # fmt: skip
    assert found["total"] == 3
    broke = found["items"][0]
    assert (broke["question"], broke["expected"], broke["live"]["verdict"]) == (
        "Question 1",
        "18 weeks",
        "right",
    )
    assert broke["candidate"]["trace_id"] == answered["candidate"]
    assert found["items"][3]["candidate"]["verdict"] == "not_run"
    assert "declined" not in found["items"][3]["candidate"]
    assert broke["live"]["declined"] is False
    assert [q["should_refuse"] for q in found["items"]] == [False, False, False, True]
    assert found["items"][3]["expected"] == "Decline to answer"
    # A question whose every answer failed still says what was expected of it.
    await reader.world.sql(
        "UPDATE question_results SET failed = 'timeout' WHERE run_id = :r AND question_id = 'q1'", r=run_id
    )
    failed = (await get(reader, org, f"/runs/{run_id}/questions?group=lookup"))["items"]
    assert [q["expected"] for q in failed if q["question_id"] == "q1"] == ["18 weeks"]
    await reader.world.sql(
        "UPDATE question_results SET failed = NULL WHERE run_id = :r AND question_id = 'q1'", r=run_id
    )
    later = await get(reader, org, f"/runs/{run_id}/questions?group=lookup&cursor=1&limit=1")
    assert [q["question_id"] for q in later["items"]] == ["q0"]
    assert (later["group"], later["total"]) == ("lookup", 2)
    only = await get(reader, org, f"/runs/{run_id}/questions?change=still_right")
    assert [q["question_id"] for q in only["items"]] == ["q2"]

    await reader.world.sql("UPDATE eval_runs SET report = NULL WHERE run_id = :r", r=run_id)
    headers = await reader.api.headers(org.user("org_admin"))
    reply = await reader.api.call("GET", f"{org.base}/runs/{run_id}", headers)
    assert (reply.status_code, reply.json()["error"]["code"]) == (409, "no_report")


async def test_models_come_from_the_running_model_layer_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation(texts=[])
    headers = await reader.api.headers(org.user("org_admin"))
    reply = await reader.api.call("GET", f"/organisations/{org.tenant.org_id}/models", headers)
    assert reply.status_code == 200, reply.text
    stub = {"provider": "stub", "model": "stub-1", "hosted": False, "pinned": True}
    assert reply.json() == {
        "connections": [{"job": job, **stub} for job in ("answer", "embed", "rerank")],
        "local_models_only": False,
    }


async def test_answers_that_went_wrong_read_back_too_stubbed_models(reader: Publisher) -> None:
    org = await reader.organisation()
    asked = {
        marker: await reader.ask(org, "member", f"{LEAVE} [[stub:{marker}]]")
        for marker in ("refuse", "broken_stream", "server_error")
    }
    for marker, trace_id in asked.items():
        view = await get(reader, org, f"/traces/{trace_id}")
        stored = await record_of(reader.world, trace_id)
        assert view["record"] == stored, marker
        assert stored["outcome"] != "answered", marker
        assert view["why"], marker
        assert all(w["sentence"] != w["code"] for w in view["why"]), (marker, view["why"])
        assert sum(t["charged_us"] for t in view["time"]) + view["unexplained_us"] == stored["total_us"], (
            marker
        )
    rows = (await get(reader, org, "/answers"))["items"]
    assert len(rows) == 3
    # The metrics read every one of them.
    found = await get(reader, org, "/analytics?metric=time.stage")
    assert (found["read"], found["matched"]) == (3, 3)
