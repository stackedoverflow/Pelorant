"""HTTP behaviour: one 404, immediate removal, audit entries, and errors that give nothing away."""

import asyncio
import json
import logging
from uuid import uuid7

import httpx
import pytest
from pelorant_platform.core import audit
from pelorant_platform.core.cli import create_platform_admin, openapi_text
from pelorant_platform.core.settings import REPO_ROOT, Settings

from tests.support import PASSWORD, Api, Tenant, World


def wire(response: httpx.Response) -> tuple[int, bytes, list[tuple[str, str]]]:
    """Everything a caller can see."""
    return response.status_code, response.content, sorted(response.headers.items())


async def test_someone_elses_and_nonexistent_are_the_same_404(api: Api, world: World) -> None:
    mine, theirs = await world.tenant(), await world.tenant()
    nothing = uuid7()
    group, grant = uuid7(), await world.grant(theirs, await world.user(None))
    await world.sql(
        "INSERT INTO groups (org_id, group_id, name) VALUES (:o, :g, 'theirs')", o=theirs.org_id, g=group
    )
    admin = await api.headers(mine.users["org_admin"])
    member = await api.headers(mine.users["member"])
    me, mine_org = mine.users["member"].user_id, mine.org_id

    # Each pair: a real thing of the other tenant, and something that doesn't exist.
    pairs: list[tuple[str, str, str, object]] = []
    outside: list[tuple[str, str, object]] = [
        ("GET", "", None),
        ("PATCH", "", {"name": "x"}),
        ("GET", "/members", None),
        ("GET", "/domains", None),
        ("GET", "/audit-log", None),
        ("GET", "/config", None),
        ("POST", "/domains", {"slug": "x", "name": "x"}),
    ]
    for method, path, body in outside:
        pairs.append(
            (method, f"/organisations/{theirs.org_id}{path}", f"/organisations/{nothing}{path}", body)
        )
    own = f"/organisations/{mine_org}"
    inside: list[tuple[str, str, object]] = [
        ("GET", "/domains/{}", None),
        ("GET", "/domains/{}/config", None),
        ("PUT", "/domains/{}/config/retrieval.fusion_k", {"value": 1}),
    ]
    for method, path, body in inside:
        pairs.append((method, own + path.format(theirs.domain), own + path.format(nothing), body))
    pairs += [
        (
            "PATCH",
            f"{own}/members/{theirs.users['member'].user_id}",
            f"{own}/members/{nothing}",
            {"name": "x"},
        ),
        ("DELETE", f"{own}/members/{theirs.users['member'].user_id}", f"{own}/members/{nothing}", None),
        ("DELETE", f"{own}/groups/{group}", f"{own}/groups/{nothing}", None),
        ("PUT", f"{own}/groups/{group}/members/{me}", f"{own}/groups/{nothing}/members/{me}", None),
        ("DELETE", f"{own}/grants/{grant}", f"{own}/grants/{nothing}", None),
        (
            "POST",
            f"{own}/members/{theirs.users['member'].user_id}/reactivate",
            f"{own}/members/{nothing}/reactivate",
            None,
        ),
        ("GET", f"{own}/domains/not-an-id", f"{own}/domains/{nothing}", None),
        ("GET", "/organisations/not-an-id", f"/organisations/{nothing}", None),
        ("GET", "/nowhere", f"/organisations/{nothing}", None),
    ]
    for method, real, missing, body in pairs:
        first, second = (
            await api.call(method, real, admin, body),
            await api.call(method, missing, admin, body),
        )
        assert first.status_code == 404, (method, real, first.text)
        assert wire(first) == wire(second), (method, real)
    # A malformed body is refused before anything is looked up, so it tells nothing either.
    wrong = [
        await api.call("POST", f"/organisations/{o}/domains", admin, {"x": 1})
        for o in (theirs.org_id, nothing)
    ]
    assert wire(wrong[0]) == wire(wrong[1])
    # A domain of their own organisation that a member isn't assigned to is just as invisible.
    hidden = await api.call("GET", f"{own}/domains/{mine.other_domain}", member)
    absent = await api.call("GET", f"{own}/domains/{nothing}", member)
    assert hidden.status_code == 404
    assert wire(hidden) == wire(absent)
    # Nothing of the other tenant changed.
    assert await world.scalar("SELECT count(*) FROM groups WHERE org_id = :o", o=theirs.org_id) == 1
    assert await world.scalar("SELECT revoked_at FROM access_grants WHERE grant_id = :g", g=grant) is None


async def test_the_organisation_cannot_be_chosen_by_the_caller(api: Api, world: World) -> None:
    mine, theirs = await world.tenant(), await world.tenant()
    admin = await api.headers(mine.users["org_admin"])
    body = {"slug": "x", "name": "x", "org_id": str(theirs.org_id)}
    refused = await api.call("POST", f"/organisations/{mine.org_id}/domains", admin, body)
    assert refused.status_code == 422
    listed = await api.call("GET", "/organisations", admin)
    assert [o["org_id"] for o in listed.json()] == [str(mine.org_id)]
    cross = {"user_id": str(theirs.users["member"].user_id), "role": "org_admin"}
    assert (await api.call("PUT", f"/organisations/{mine.org_id}/roles", admin, cross)).status_code == 404
    cross = {"user_id": str(mine.users["member"].user_id), "role": "member", "domain_id": str(theirs.domain)}
    assert (await api.call("PUT", f"/organisations/{mine.org_id}/roles", admin, cross)).status_code == 404


async def test_removing_a_role_applies_to_the_very_next_request(api: Api, world: World) -> None:
    tenant = await world.tenant()
    admin, owner = (
        await api.headers(tenant.users["org_admin"]),
        await api.headers(tenant.users["domain_owner"]),
    )
    url = f"/organisations/{tenant.org_id}/domains/{tenant.domain}/config"
    assert (await api.call("GET", url, owner)).status_code == 200
    query = f"user_id={tenant.users['domain_owner'].user_id}&role=domain_owner&domain_id={tenant.domain}"
    assert (
        await api.call("DELETE", f"/organisations/{tenant.org_id}/roles?{query}", admin)
    ).status_code == 204
    assert (await api.call("GET", url, owner)).status_code == 404  # the same token


async def test_removing_a_member_applies_to_the_very_next_request(api: Api, world: World) -> None:
    tenant = await world.tenant()
    member = tenant.users["member"]
    admin, theirs = await api.headers(tenant.users["org_admin"]), await api.sign_in(member.email)
    headers = {"Authorization": f"Bearer {theirs['access_token']}"}
    assert (await api.call("GET", "/me", headers)).status_code == 200
    url = f"/organisations/{tenant.org_id}/members/{member.user_id}"
    assert (await api.call("DELETE", url, admin)).status_code == 204
    assert (await api.call("GET", "/me", headers)).status_code == 401
    refreshed = await api.client.post("/auth/refresh", json={"refresh_token": theirs["refresh_token"]})
    assert refreshed.status_code == 401
    roles = await world.scalar("SELECT count(*) FROM role_assignments WHERE user_id = :u", u=member.user_id)
    assert roles == 0


async def test_a_reactivated_member_returns_with_nothing_old(api: Api, world: World) -> None:
    tenant = await world.tenant()
    member = tenant.users["member"]
    admin = await api.headers(tenant.users["org_admin"])
    before = await api.sign_in(member.email)
    url = f"/organisations/{tenant.org_id}/members/{member.user_id}"
    assert (await api.call("DELETE", url, admin)).status_code == 204
    assert await world.scalar("SELECT count(*) FROM auth_sessions WHERE user_id = :u", u=member.user_id) == 0
    assert (await api.call("POST", f"{url}/reactivate", admin)).status_code == 204
    old = await api.client.post("/auth/refresh", json={"refresh_token": before["refresh_token"]})
    assert old.status_code == 401
    me = await api.call("GET", "/me", await api.headers(member))
    assert (me.json()["roles"], me.json()["domains"]) == ([], [])
    actions = await world.sql("SELECT action FROM audit_log WHERE org_id = :o", o=tenant.org_id)
    assert {"member.deactivate", "member.reactivate"} <= {a[0] for a in actions}


async def test_organisation_health_is_numbers_only(api: Api, world: World) -> None:
    tenant = await world.tenant()
    support = await api.headers(await world.user(None))
    rows = (await api.call("GET", "/organisations/health", support)).json()
    mine = next(r for r in rows if r["org_id"] == str(tenant.org_id))
    assert (mine["members"], mine["domains"], mine["documents"], mine["cost_nano_30d"]) == (4, 2, 0, 0)
    assert mine["last_question_at"] is None
    assert (await api.call("GET", f"/organisations/{tenant.org_id}/domains", support)).status_code == 403


async def test_platform_defaults_and_their_audit_trail(api: Api, world: World) -> None:
    tenant = await world.tenant()
    platform = await world.user(None)
    support = await api.headers(platform)
    admin = await api.headers(tenant.users["org_admin"])
    key = "retrieval.keyword_weight_bp"
    org = f"/organisations/{tenant.org_id}/config"

    async def inherited() -> tuple[object, object]:
        values = (await api.call("GET", org, admin)).json()
        found = next(v for v in values if v["key"] == key)
        return found["value"], found["origin"]

    set_to = await api.call("PUT", f"/platform/config/{key}", support, {"value": 5000})
    assert set_to.status_code == 200, set_to.text
    assert await inherited() == (5000, "platform")
    assert (await api.call("DELETE", f"/platform/config/{key}", support)).status_code == 200
    assert await inherited() == (10000, "platform")
    entries = (await api.call("GET", "/platform/audit-log?limit=200", support)).json()
    mine = [e["action"] for e in entries if e["actor_id"] == str(platform.user_id)]
    assert mine == ["config.clear", "config.set"]


async def test_group_and_grant_removal_apply_at_once(api: Api, world: World) -> None:
    tenant = await world.tenant()
    org = f"/organisations/{tenant.org_id}"
    admin = await api.headers(tenant.users["org_admin"])
    platform = await world.user(None)
    support = await api.headers(platform)
    member = tenant.users["member"]

    group = (await api.call("POST", f"{org}/groups", admin, {"name": "Payroll"})).json()["id"]
    assert (await api.call("PUT", f"{org}/groups/{group}/members/{member.user_id}", admin)).status_code == 204
    (groups,) = (await api.call("GET", f"{org}/groups", admin)).json()
    assert groups["members"] == [str(member.user_id)]
    assert (
        await api.call("DELETE", f"{org}/groups/{group}/members/{member.user_id}", admin)
    ).status_code == 204
    assert (await api.call("GET", f"{org}/groups", admin)).json()[0]["members"] == []

    assert (await api.call("GET", f"{org}/audit-log", support)).status_code == 403
    body = {"admin_email": platform.email, "reason": "A support ticket", "hours": 2}
    grant = (await api.call("POST", f"{org}/grants", admin, body)).json()["id"]
    (listed,) = (await api.call("GET", f"{org}/grants", admin)).json()
    assert (listed["admin_name"], listed["active"]) == ("Test person", True)
    seen = await api.call("GET", f"{org}/audit-log", support)
    assert seen.status_code == 200
    # Using the grant is itself recorded, in the same transaction as the read.
    used = [e for e in seen.json() if e["action"] == "grant.use"]
    assert used[0]["grant_id"] == grant
    assert used[0]["actor_id"] == str(platform.user_id)
    assert used[0]["object_id"] == "org.read_audit_log"
    # An action that needs no grant doesn't count as using one.
    assert (await api.call("GET", org, support)).status_code == 200
    again = (await api.call("GET", f"{org}/audit-log", admin)).json()
    assert {e["object_id"] for e in again if e["action"] == "grant.use"} == {"org.read_audit_log"}
    assert (await api.call("DELETE", f"{org}/grants/{grant}", admin)).status_code == 204
    assert (await api.call("GET", f"{org}/audit-log", support)).status_code == 403


async def test_a_grant_is_only_for_platform_admins_and_at_most_seven_days(api: Api, world: World) -> None:
    tenant, other = await world.tenant(), await world.tenant()
    url = f"/organisations/{tenant.org_id}/grants"
    admin = await api.headers(tenant.users["org_admin"])
    for email in (other.users["member"].email, "nobody@example.test"):
        reply = await api.call("POST", url, admin, {"admin_email": email, "reason": "r", "hours": 1})
        assert reply.json()["error"]["code"] == "not_platform_admin"
    platform = await world.user(None)
    too_long = await api.call(
        "POST", url, admin, {"admin_email": platform.email, "reason": "r", "hours": 169}
    )
    assert too_long.status_code == 422
    most = await api.call("POST", url, admin, {"admin_email": platform.email, "reason": "r", "hours": 168})
    assert most.status_code == 201


async def test_every_administrative_write_is_audited(api: Api, world: World) -> None:
    platform = await world.user(None)
    support = await api.headers(platform)
    slug = f"s-{uuid7().hex}"
    body = {
        "slug": slug,
        "name": "New",
        "admin_email": f"{slug}@example.test",
        "admin_name": "A",
        "admin_password": PASSWORD,
    }
    org = f"/organisations/{(await api.call('POST', '/organisations', support, body)).json()['id']}"
    pair = await api.sign_in(f"{slug}@example.test")
    admin = {"Authorization": f"Bearer {pair['access_token']}"}

    async def write(method: str, path: str, data: object = None) -> httpx.Response:
        response = await api.call(method, org + path, admin, data)
        assert response.status_code < 300, (method, path, response.text)
        return response

    await write("PATCH", "", {"name": "Renamed", "local_models_only": True})
    domain = (await write("POST", "/domains", {"slug": "hr", "name": "HR"})).json()["id"]
    person = {"email": f"m-{slug}@example.test", "name": "M", "password": PASSWORD}
    user = (await write("POST", "/members", person)).json()["id"]
    await write("PATCH", f"/members/{user}", {"name": "M2"})
    await write("PUT", "/roles", {"user_id": user, "role": "member", "domain_id": domain})
    await write("DELETE", f"/roles?user_id={user}&role=member&domain_id={domain}")
    group = (await write("POST", "/groups", {"name": "G"})).json()["id"]
    await write("PUT", f"/groups/{group}/members/{user}")
    await write("DELETE", f"/groups/{group}/members/{user}")
    await write("DELETE", f"/groups/{group}")
    grant = {"admin_email": platform.email, "reason": "r", "hours": 1}
    grant_id = (await write("POST", "/grants", grant)).json()["id"]
    await write("DELETE", f"/grants/{grant_id}")
    await write("PUT", "/config/retrieval.fusion_k", {"value": 7})
    await write("DELETE", "/config/retrieval.fusion_k")
    await write("PUT", f"/domains/{domain}/config/answer.degraded_policy", {"value": "answer"})
    await write("DELETE", f"/members/{user}")
    entries = (await api.call("GET", f"{org}/audit-log?limit=200", admin)).json()
    assert sorted(e["action"] for e in entries) == sorted(
        [
            "org.create",
            "org.update",
            "domain.create",
            "member.add",
            "member.rename",
            "role.assign",
            "role.remove",
            "group.create",
            "group.add_member",
            "group.remove_member",
            "group.delete",
            "grant.create",
            "grant.revoke",
            "config.set",
            "config.clear",
            "config.set",
            "member.deactivate",
        ]
    )
    written = json.dumps(entries)
    assert "@" not in written, "the audit log holds IDs, not addresses"


async def test_a_write_and_its_audit_entry_succeed_or_fail_together(
    api: Api, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant = await world.tenant()
    admin = await api.headers(tenant.users["org_admin"])

    async def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("audit store failed")

    monkeypatch.setattr(audit, "record", broken)
    url = f"/organisations/{tenant.org_id}/domains"
    assert (await api.call("POST", url, admin, {"slug": "new", "name": "n"})).status_code == 500
    assert await world.scalar("SELECT count(*) FROM domains WHERE org_id = :o", o=tenant.org_id) == 2


async def test_a_constraint_clash_is_a_conflict_not_a_crash(api: Api, world: World) -> None:
    # A deactivated account is invisible to the pre-check, so only the unique index catches it.
    gone = (await world.tenant()).users["member"]
    await world.sql("UPDATE users SET active = false WHERE user_id = :u", u=gone.user_id)
    support = await api.headers(await world.user(None))
    slug = f"s-{uuid7().hex}"
    body = {
        "slug": slug,
        "name": "n",
        "admin_email": gone.email,
        "admin_name": "a",
        "admin_password": PASSWORD,
    }
    reply = await api.call("POST", "/organisations", support, body)
    assert reply.status_code == 409
    assert gone.email not in reply.text
    assert await world.scalar("SELECT count(*) FROM orgs WHERE slug = :s", s=slug) == 0


async def test_the_audit_log_pages_without_skipping_entries(api: Api, world: World) -> None:
    tenant = await world.tenant()
    admin = await api.headers(tenant.users["org_admin"])
    # One statement, so all five share a timestamp.
    await world.sql(
        "INSERT INTO audit_log (org_id, entry_id, action, object_kind, object_id) "
        "SELECT :o, gen_random_uuid(), 'seed', 'org', 'x' FROM generate_series(1, 5)",
        o=tenant.org_id,
    )
    url, seen, cursor = f"/organisations/{tenant.org_id}/audit-log?limit=2", [], ""
    while page := (await api.call("GET", url + cursor, admin)).json():
        seen += [e["entry_id"] for e in page]
        cursor = f"&before={page[-1]['entry_id']}"
    assert len(seen) == len(set(seen)) == 5


async def test_the_last_admin_stays(api: Api, world: World) -> None:
    tenant = await world.tenant()
    admin = tenant.users["org_admin"]
    headers = await api.headers(admin)
    org = f"/organisations/{tenant.org_id}"
    removed = await api.call("DELETE", f"{org}/roles?user_id={admin.user_id}&role=org_admin", headers)
    assert removed.json()["error"]["code"] == "last_admin"
    assert (await api.call("DELETE", f"{org}/members/{admin.user_id}", headers)).status_code == 409


async def test_two_admins_cannot_remove_each_other_at_once(api: Api, world: World) -> None:
    for _ in range(3):
        tenant = await world.tenant()
        first = tenant.users["org_admin"]
        second = await world.user(tenant.org_id)
        await world.role(second, "org_admin")
        a, b = await api.headers(first), await api.headers(second)
        org = f"/organisations/{tenant.org_id}/roles"
        replies = await asyncio.gather(
            api.call("DELETE", f"{org}?user_id={second.user_id}&role=org_admin", a),
            api.call("DELETE", f"{org}?user_id={first.user_id}&role=org_admin", b),
        )
        assert sorted(r.status_code for r in replies)[0] == 204
        assert sum(r.status_code == 204 for r in replies) == 1, [r.text for r in replies]
        left = await world.scalar(
            "SELECT count(*) FROM role_assignments WHERE org_id = :o AND role = 'org_admin'", o=tenant.org_id
        )
        assert left == 1


async def _address_in_use(api: Api, tenant: Tenant, email: str, headers: dict[str, str]) -> httpx.Response:
    person = {"email": email, "name": "n", "password": PASSWORD}
    return await api.call("POST", f"/organisations/{tenant.org_id}/members", headers, person)


async def test_errors_and_logs_give_away_nothing(
    api: Api, world: World, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine, theirs = await world.tenant(), await world.tenant()
    admin = await api.headers(mine.users["org_admin"])
    caplog.set_level(logging.DEBUG)
    elsewhere = await _address_in_use(api, mine, theirs.users["member"].email, admin)
    here = await _address_in_use(api, mine, mine.users["member"].email.upper(), admin)
    assert elsewhere.status_code == 409
    assert wire(elsewhere) == wire(here), "the reply must not say whose account it is"

    # A validation error names fields, never values.
    bad = await api.client.post("/auth/sign-in", json={"email": "secret@example.test", "password": 12345678})
    assert bad.status_code == 422
    assert "secret" not in bad.text
    assert "12345678" not in bad.text

    async def exploding(*args: object, **kwargs: object) -> None:
        raise RuntimeError("SELECT * FROM users WHERE email = 'leak@example.test'")

    monkeypatch.setattr(audit, "record", exploding)
    broken = await _address_in_use(api, mine, "leak@example.test", admin)
    assert broken.status_code == 500
    for output in (broken.text, caplog.text):
        assert "leak@example.test" not in output
        assert "SELECT" not in output


async def test_health_and_unknown_methods(api: Api) -> None:
    assert (await api.client.get("/health")).json() == {"status": "ok"}
    assert wire(await api.client.delete("/health")) == wire(await api.client.get("/nowhere"))


async def test_the_command_line_creates_the_first_platform_admin(api: Api, settings: Settings) -> None:
    email = f"first-{uuid7().hex}@example.test"
    await create_platform_admin(settings.owner_url(), email, "First", PASSWORD)
    pair = await api.sign_in(email)
    me = await api.call("GET", "/me", {"Authorization": f"Bearer {pair['access_token']}"})
    assert me.json()["user"]["platform_admin"] is True
    with pytest.raises(ValueError, match="already exists"):
        await create_platform_admin(settings.owner_url(), email.upper(), "Second", PASSWORD)
    with pytest.raises(ValueError, match="at least"):
        await create_platform_admin(settings.owner_url(), "x@example.test", "x", "short")


def test_the_checked_in_openapi_file_is_current() -> None:
    checked_in = (REPO_ROOT / "platform" / "openapi.json").read_text(encoding="utf-8")
    assert checked_in == openapi_text(), "run: uv run pelorant-platform openapi"
