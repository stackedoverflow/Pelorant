"""Documents and releases through the API, with real Postgres, Qdrant and SeaweedFS. The model
layer is a real one of the test's own with stub connections."""

import json
from dataclasses import replace
from typing import Any
from uuid import UUID

import jsonschema
import pytest
from pelorant_platform.core.settings import REPO_ROOT
from pelorant_platform.ingest.models import ModelFailed, ModelLayer
from pelorant_platform.ingest.work import Services
from pelorant_platform.releases.manifest import digest
from qdrant_client import QdrantClient
from sqlalchemy import text

from tests.ingest_support import (
    Domain,
    StubModels,
    drain,
    make_domain,
    pdf,
    zip_bomb,
)
from tests.ingest_support import (
    app_api as app_api,
)
from tests.ingest_support import (
    domain as domain,
)
from tests.ingest_support import (
    qdrant as qdrant,
)
from tests.ingest_support import (
    services as services,
)
from tests.ingest_support import (
    stub_models as stub_models,
)
from tests.support import World

LEAVE = "# Leave\n\nStaff get 18 weeks of parental leave.\n\n## Carers\n\nCarers get 5 days.\n"


def points(qdrant: QdrantClient, models: StubModels, document_id: str) -> list[dict[str, object]]:
    from qdrant_client import models as q

    where = q.Filter(must=[q.FieldCondition(key="document_id", match=q.MatchValue(value=document_id))])
    found, _ = qdrant.scroll(models.collection, scroll_filter=where, limit=200, with_vectors=False)
    return [dict(p.payload or {}) for p in found]


async def test_upload_parse_release_and_index_stubbed(
    domain: Domain, services: Services, qdrant: QdrantClient, stub_models: StubModels
) -> None:
    sent = await domain.upload("leave.md", LEAVE.encode(), title="Leave policy")
    assert sent.status_code == 202, sent.text
    document_id = sent.json()["document_id"]
    assert (await domain.get(f"/documents/{document_id}"))["state"] == "waiting"
    await drain(services)

    detail = await domain.get(f"/documents/{document_id}")
    assert (detail["state"], detail["current_version"], detail["problems"]) == ("ready", "1", 0)
    view = await domain.get(f"/documents/{document_id}/versions/1")
    assert view["text"] == LEAVE
    for chunk in view["chunks"]:
        assert view["text"][chunk["spans"][0]["start"] : chunk["spans"][0]["end"]].strip()

    release = await domain.release(services)
    assert (release["state"], release["documents"]) == ("ready", 1)
    schema = json.loads((REPO_ROOT / "contracts" / "records.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(release["manifest"], schema["$defs"]["release_manifest"] | {"$defs": schema["$defs"]})
    assert release["release_id"] == digest(release["manifest"])
    assert release["passages"] == len(view["chunks"])
    assert set(release["warnings"]) == {"threshold_not_tuned"}
    held = points(qdrant, stub_models, document_id)
    assert len(held) == release["passages"]
    assert held[0]["tenant"] == f"{domain.tenant.org_id}:{domain.tenant.domain}"
    assert held[0]["access"] == [domain.staff]
    assert not any("parental" in str(p) for p in held)  # IDs, dates and groups only

    # The same manifest is the same release, and nothing is embedded again.
    paid = len(services.models.sent)  # type: ignore[attr-defined]
    again = await domain.release(services)
    assert again["release_id"] == release["release_id"]
    assert len(services.models.sent) == paid == release["passages"]  # type: ignore[attr-defined]


async def test_the_same_bytes_change_nothing_and_new_bytes_make_a_version_stubbed(
    domain: Domain, services: Services
) -> None:
    document_id = await domain.add("leave.md", LEAVE)
    await drain(services)
    same = await domain.upload("leave.md", LEAVE.encode())
    assert same.status_code == 200
    assert same.json() == {"document_id": document_id, "version": "1", "job_id": None, "unchanged": True}
    newer = await domain.upload("leave.md", (LEAVE + "\nMore.\n").encode())
    assert (newer.status_code, newer.json()["version"]) == (202, "2")
    await drain(services)
    first = (await domain.release(services))["passages"]
    detail = await domain.get(f"/documents/{document_id}")
    assert [v["version"] for v in detail["history"]] == ["2", "1"]
    assert first > 0
    assert detail["history"][0]["releases"][0]["number"] == 1
    taken = await domain.upload("leave.md", b"Other text entirely.", version="1")
    assert taken.status_code == 409
    moved = await domain.upload("leave.md", b"Other text entirely.", groups=[domain.managers])
    assert moved.status_code == 409


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("a.exe", b"MZ\x90\x00\x03", "unsupported_type"),
        ("a.txt", b"\xff\xfe\x00bad", "unsupported_type"),
        ("a.docx", b"PK\x03\x04 not really", "unsupported_type"),
        ("a.pdf", b"", "empty_file"),
        ("bomb.docx", zip_bomb(), "unpacks_too_large"),
        ("big.txt", b"a" * (50 * 1024 * 1024 + 1), "too_large"),
    ],
    ids=["binary", "not-utf8", "bad-zip", "empty", "zip-bomb", "over-50MB"],
)
async def test_files_are_judged_by_their_bytes_and_their_size_stubbed(
    domain: Domain, name: str, data: bytes, code: str
) -> None:
    response = await domain.upload(name, data)
    assert response.status_code in (400, 413), response.text[:200]
    assert response.json()["error"]["code"] == code
    assert (await domain.get("/documents"))["items"] == []


async def test_a_damaged_file_fails_with_a_code_and_blocks_the_release_stubbed(
    domain: Domain, services: Services
) -> None:
    document_id = await domain.add("broken.pdf", b"%PDF-1.4 nothing else")
    services.queue._backoff = services.queue._backoff * 0  # type: ignore[attr-defined]
    await drain(services)
    detail = await domain.get(f"/documents/{document_id}")
    assert detail["state"] == "failed"
    assert detail["history"][0]["error"] == "encrypted_or_damaged"
    draft = await domain.get("/releases/draft")
    assert [n["state"] for n in draft["not_ready"]] == ["failed"]
    refused = await domain.post("/releases", {"note": ""}, status=409)
    assert refused["error"]["code"] == "documents_not_ready"


async def test_nobody_from_outside_can_tell_a_document_exists_stubbed(
    domain: Domain, services: Services, app_api: object, world: World, qdrant: QdrantClient
) -> None:
    hers = await domain.add("pay.md", "# Pay\n\nManagers only.\n", groups=[domain.managers])
    ours = await domain.add("leave.md", LEAVE)
    await drain(services)
    release = await domain.release(services)
    other = await make_domain(domain.api, world)

    assert [d["document_id"] for d in (await domain.get("/documents", domain.member))["items"]] == [ours]
    base = f"{domain.url}/documents/{hers}"
    hidden = ["", "/versions/1", "/versions/1/original", "/versions/1/pages/1.png"]
    for who in (domain.member, other.owner, other.admin):
        for suffix in hidden:
            response = await domain.api.client.get(base + suffix, headers=who)
            assert response.status_code == 404, (suffix, response.text)
    # The other organisation's own paths don't reach it either.
    for suffix in hidden:
        response = await domain.api.client.get(f"{other.url}/documents/{ours}{suffix}", headers=other.owner)
        assert response.status_code == 404
    for path in (f"/releases/{release['release_id']}", "/releases", "/traffic", "/jobs"):
        assert (await domain.api.client.get(domain.url + path, headers=other.owner)).status_code == 404
        assert (await domain.api.client.get(domain.url + path, headers=domain.member)).status_code == 403
    job = (await domain.get("/jobs"))[0]["job_id"]
    theirs = f"/organisations/{other.tenant.org_id}/jobs/{job}"
    assert (await domain.api.client.get(theirs, headers=other.owner)).status_code == 404
    assert (
        await other.api.client.get(f"{other.url}/releases/{release['release_id']}", headers=other.owner)
    ).status_code == 404

    # A member may read, never write. A group from another organisation names nothing.
    assert (await domain.upload("x.md", b"x", who=domain.member)).status_code == 403
    response = await domain.api.call("DELETE", base, domain.member, {"reason": "no"})
    assert response.status_code in (403, 404)
    assert (await domain.upload("x.md", b"x", groups=[other.staff])).status_code == 422
    foreign = await domain.api.call("PUT", base + "/access", domain.owner, {"access_groups": [other.staff]})
    assert foreign.status_code == 422
    nowhere = await domain.api.call("DELETE", f"{other.url}/documents/{ours}", other.owner, {"reason": "r"})
    assert nowhere.status_code == 404


async def test_an_owner_can_choose_groups_before_any_document_exists_stubbed(
    domain: Domain, world: World
) -> None:
    offered = await domain.get("/access-groups")
    assert {g["group_id"] for g in offered} >= {domain.staff, domain.managers}
    # Who is in a group stays with the organisation's admins.
    assert all(set(g) == {"group_id", "name"} for g in offered)
    other = await make_domain(domain.api, world)
    theirs = {g["group_id"] for g in await other.get("/access-groups")}
    assert theirs
    assert theirs.isdisjoint(g["group_id"] for g in offered)
    path = domain.url + "/access-groups"
    assert (await domain.api.client.get(path, headers=domain.member)).status_code == 403
    assert (await domain.api.client.get(path, headers=other.owner)).status_code == 404


async def test_changing_access_changes_the_search_index_at_once_stubbed(
    domain: Domain, services: Services, qdrant: QdrantClient, stub_models: StubModels
) -> None:
    document_id = await domain.add("leave.md", LEAVE)
    await drain(services)
    await domain.release(services)
    url = f"{domain.url}/documents/{document_id}/access"
    changed = await domain.api.call("PUT", url, domain.owner, {"access_groups": [domain.managers]})
    assert changed.status_code == 200, changed.text
    assert [g["group_id"] for g in changed.json()["access_groups"]] == [domain.managers]
    assert {tuple(p["access"]) for p in points(qdrant, stub_models, document_id)} == {(domain.managers,)}  # type: ignore[arg-type]
    assert (await domain.get("/documents", domain.member))["items"] == []


async def test_search_is_narrowed_before_the_change_is_saved_stubbed(
    domain: Domain,
    services: Services,
    qdrant: QdrantClient,
    stub_models: StubModels,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If saving fails after the index was narrowed, search is narrower than the database, never wider."""
    from pelorant_platform.core import audit

    document_id = await domain.add("leave.md", LEAVE)
    await drain(services)
    await domain.release(services)

    async def fail(*_: object, **__: object) -> None:
        raise RuntimeError("the database went away")

    monkeypatch.setattr(audit, "record", fail)
    url = f"{domain.url}/documents/{document_id}/access"
    response = await domain.api.call("PUT", url, domain.owner, {"access_groups": [domain.managers]})
    assert response.status_code == 500
    assert {tuple(p["access"]) for p in points(qdrant, stub_models, document_id)} == {()}  # type: ignore[arg-type]


async def test_a_document_deleted_before_it_is_built_is_never_parsed_or_indexed_stubbed(
    domain: Domain, services: Services, qdrant: QdrantClient, stub_models: StubModels
) -> None:
    stays = await domain.add("leave.md", LEAVE)
    goes = await domain.add("pay.md", "# Pay\n\nPay day is the 28th.\n")
    await drain(services)
    never_parsed = await domain.add("new.md", "# New\n\nNot read yet.\n")
    for document_id in (never_parsed,):
        url = f"{domain.url}/documents/{document_id}"
        assert (await domain.api.call("DELETE", url, domain.owner, {"reason": "r"})).status_code == 202
    await domain.post("/releases", {"note": ""}, status=202)
    url = f"{domain.url}/documents/{goes}"
    assert (await domain.api.call("DELETE", url, domain.owner, {"reason": "r"})).status_code == 202
    assert [d["document_id"] for d in (await domain.get("/documents"))["items"]] == [stays]
    assert (await domain.api.client.get(url, headers=domain.owner)).status_code == 404

    # The build runs first, before any purge: it must leave the deleted document out by itself.
    build_only = services.queue.claim

    async def builds(_: list[str]) -> object:
        return await build_only(["index.build"])

    services.queue.claim = builds  # type: ignore[method-assign,assignment]
    await drain(services)
    assert points(qdrant, stub_models, goes) == []
    assert points(qdrant, stub_models, stays)
    services.queue.claim = build_only  # type: ignore[method-assign]
    sent = len(services.models.sent)  # type: ignore[attr-defined]
    await drain(services)
    assert len(services.models.sent) == sent  # type: ignore[attr-defined]
    assert {d["purged_at"] is not None for d in await domain.get("/deletions")} == {True}
    assert not any("Not read yet" in t or "28th" in t for t in services.models.sent)  # type: ignore[attr-defined]


async def test_what_to_do_without_a_score_follows_the_threshold_stubbed(
    domain: Domain, services: Services
) -> None:
    await domain.add("leave.md", LEAVE)
    await drain(services)

    async def ranking(**changes: object) -> dict[str, Any]:
        made = await domain.release(services, "n", **changes)
        reranker: dict[str, Any] = made["manifest"]["reranker"]
        return reranker

    async def origin() -> tuple[str, str]:
        rows = (await domain.get("/releases/draft"))["settings"]
        row = next(s for s in rows if s["path"] == "reranker.degraded_policy")
        return row["value"], row["origin"]

    # No line is tuned, so a score decides nothing and there is nothing to refuse for.
    untuned = await ranking()
    assert (untuned["degraded_policy"], untuned["candidates"]) == ("answer", 30)
    assert await origin() == ("answer", "built_in")
    assert (await ranking(refusal_threshold=500_000))["degraded_policy"] == "refuse"
    reply = await domain.api.client.put(
        f"{domain.url}/config/answer.refusal_threshold_micro", headers=domain.owner, json={"value": 500_000}
    )
    assert reply.status_code < 300, reply.text
    assert await origin() == ("refuse", "built_in")
    # A choice somebody made is kept, whatever the threshold.
    chosen = await ranking(**{"reranker.degraded_policy": "answer", "reranker.candidates": 5})
    assert (chosen["degraded_policy"], chosen["candidates"]) == ("answer", 5)
    reply = await domain.api.client.put(
        f"{domain.url}/config/answer.degraded_policy", headers=domain.owner, json={"value": "answer"}
    )
    assert reply.status_code < 300, reply.text
    assert await origin() == ("answer", "domain")


async def test_promotion_needs_a_gate_decision_or_a_reason_stubbed(
    domain: Domain, services: Services, world: World
) -> None:
    await domain.add("leave.md", LEAVE)
    await drain(services)
    one = await domain.release(services, "first")
    two = await domain.release(services, "narrower", **{"reranker.keep": 3})
    assert (one["number"], two["number"]) == (1, 2)
    assert two["index_id"] == one["index_id"]
    assert two["config_id"] != one["config_id"]
    changes = await domain.get(f"/releases/{two['release_id']}/changes?from={one['release_id']}")
    assert changes == [{"path": "reranker.keep", "before": "8", "after": "3", "document": None}]

    first = await domain.post(f"/releases/{one['release_id']}/promote", {})
    assert first["live"]["number"] == 1
    assert first["history"][0]["gated"] == "first_release"
    refused = await domain.post(f"/releases/{two['release_id']}/promote", {}, status=400)
    assert refused["error"]["code"] == "promotion_needs_gate"
    # A decision that says promote, but about the pair the other way round.
    wrong = await decision(world, domain, live=two["release_id"], candidate=one["release_id"], said="promote")
    await domain.post(f"/releases/{two['release_id']}/promote", {"decision_id": wrong}, status=400)
    # Or measured against a release that isn't the live one.
    other = await domain.release(services, "never live", **{"reranker.keep": 4})
    against = await decision(
        world, domain, live=other["release_id"], candidate=two["release_id"], said="promote"
    )
    await domain.post(f"/releases/{two['release_id']}/promote", {"decision_id": against}, status=400)
    held = await decision(world, domain, live=one["release_id"], candidate=two["release_id"], said="hold")
    await domain.post(f"/releases/{two['release_id']}/promote", {"decision_id": held}, status=400)
    stale = await decision(
        world, domain, live=one["release_id"], candidate=two["release_id"], said="promote", then="roll_back"
    )
    await domain.post(f"/releases/{two['release_id']}/promote", {"decision_id": stale}, status=400)
    good = await decision(world, domain, live=one["release_id"], candidate=two["release_id"], said="promote")
    passed = await domain.post(f"/releases/{two['release_id']}/promote", {"decision_id": good})
    assert (passed["live"]["number"], passed["live"]["gated"]) == (2, "passed")

    back = {"release_id": other["release_id"], "reason": "worse"}
    await domain.post("/releases/roll-back", back, status=422)
    rolled = await domain.post("/releases/roll-back", {"release_id": one["release_id"], "reason": "worse"})
    assert (rolled["live"]["number"], rolled["history"][0]["change"]) == (1, "roll_back")
    rows = {r["number"]: r for r in await domain.get("/releases")}
    assert (rows[1]["state"], rows[2]["state"], rows[3]["state"]) == ("live", "retired", "ready")
    assert rows[2]["live_until"] is not None
    forced = await domain.post(f"/releases/{two['release_id']}/promote", {"reason": "needed today"})
    assert (forced["live"]["gated"], forced["history"][0]["reason"]) == ("without_gate", "needed today")


async def test_a_release_whose_models_are_gone_cannot_go_live_but_an_outage_never_blocks_a_roll_back_stubbed(
    domain: Domain, services: Services, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await domain.add("leave.md", LEAVE)
    await drain(services)
    one = await domain.release(services, "first")
    two = await domain.release(services, "narrower", **{"reranker.keep": 3})
    await domain.post(f"/releases/{one['release_id']}/promote", {})
    await domain.post(f"/releases/{two['release_id']}/promote", {"reason": "trying it"})
    now = await services.models.connections()
    back = {"release_id": one["release_id"], "reason": "worse"}

    def running(answer: object) -> None:
        async def connections(_: ModelLayer) -> object:
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(ModelLayer, "connections", connections)

    for job, name in (("embed", "embedding"), ("rerank", "reranker"), ("answer", "answer")):
        was = now[job]
        for other in (replace(was, model="x"), replace(was, revision="x"), replace(was, provider="x")):
            running(now | {job: other})
            refused = await domain.post("/releases/roll-back", back, status=409)
            assert refused["error"]["code"] == "models_changed"
            assert f"the {name} model" in refused["error"]["message"]
    running({job: c for job, c in now.items() if job != "rerank"})
    refused = await domain.post(f"/releases/{one['release_id']}/promote", {"reason": "try"}, status=409)
    assert "none is set up" in refused["error"]["message"]
    assert (await domain.get("/traffic"))["live"]["number"] == 2

    running(ModelFailed("models_unreachable"))
    assert (await domain.post("/releases/roll-back", back))["live"]["number"] == 1
    async with world.engine.connect() as conn:
        told = await conn.scalar(
            text("SELECT detail->>'models_checked' FROM audit_log WHERE object_id = :r AND action = :a"),
            {"r": one["release_id"], "a": "release.roll_back"},
        )
    assert told == "false"


async def decision(
    world: World, domain: Domain, *, live: str, candidate: str, said: str, then: str | None = None
) -> str:
    """A run and its decisions, written as the eval job will write them."""
    from uuid import uuid7

    run_id, ids = uuid7(), []
    await world.sql(
        "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, live_release, candidate_release, test_set, "
        "test_set_version, record) VALUES (:o, :r, :d, 'comparison', 'complete', :live, :new, 'sealed', '1', '{}')",
        o=domain.tenant.org_id,
        r=run_id,
        d=domain.tenant.domain,
        live=live,
        new=candidate,
    )
    for look, verdict in enumerate([said, then] if then else [said], 1):
        ids.append(str(uuid7()))
        await world.sql(
            "INSERT INTO gate_decisions (org_id, decision_id, run_id, look, decision, record) "
            "VALUES (:o, :x, :r, :n, :v, '{}')",
            o=domain.tenant.org_id,
            x=UUID(ids[-1]),
            r=run_id,
            n=look,
            v=verdict,
        )
    return ids[0]


async def test_a_release_waits_for_every_document_stubbed(domain: Domain) -> None:
    await domain.add("leave.md", LEAVE)
    refused = await domain.post("/releases", {"note": ""}, status=409)
    assert refused["error"]["code"] == "documents_not_ready"
    draft = await domain.get("/releases/draft")
    assert (draft["documents"], [n["state"] for n in draft["not_ready"]]) == (0, ["waiting"])
    bad = await domain.post("/releases", {"note": "", "changes": {"fusion.k": 0}}, status=422)
    assert "fusion.k" in bad["error"]["message"]


async def test_an_original_is_only_ever_a_download_stubbed(domain: Domain, services: Services) -> None:
    html = "# Page\n\n<script>alert(1)</script>\n"
    document_id = await domain.add('x".md', html, title='Bad "name".html')
    refused = await domain.upload("y.md", b"text", title="two\nlines")
    assert refused.status_code == 422
    await drain(services)
    response = await domain.api.client.get(
        f"{domain.url}/documents/{document_id}/versions/1/original", headers=domain.owner
    )
    assert response.content == html.encode()
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in response.headers["content-security-policy"]
    assert (
        await domain.api.client.get(
            f"{domain.url}/documents/{document_id}/versions/1/pages/1.png", headers=domain.owner
        )
    ).status_code == 404


async def test_a_pdf_page_can_be_drawn_stubbed(domain: Domain) -> None:
    document_id = await domain.add("a.pdf", pdf("Parental leave is 18 weeks."))
    url = f"{domain.url}/documents/{document_id}/versions/1/pages"
    drawn = await domain.api.client.get(f"{url}/1.png", headers=domain.owner)
    assert drawn.status_code == 200, drawn.text
    assert drawn.content.startswith(b"\x89PNG")
    for page in (0, 2):
        assert (await domain.api.client.get(f"{url}/{page}.png", headers=domain.owner)).status_code == 404
