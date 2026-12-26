"""Generated from contracts/permissions.json: every role and action, in the function and over HTTP."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID, uuid7

import pytest
from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.permissions import Level, Subject, authorize
from pelorant_platform.core.settings import REPO_ROOT

from tests.support import Api, Tenant, User, World

DATA = json.loads((REPO_ROOT / "contracts" / "permissions.json").read_text())
ACTIONS: dict[str, dict[str, str]] = DATA["actions"]
ORG_ROLES = ["org_admin", "domain_owner", "reviewer", "member"]


def expected(role: str, action: str, *, own_domain: bool, grant: bool = False) -> Level:
    """The file's own words (its `_note`), written out separately from the code under test."""
    value = ACTIONS[action][role]
    if value == "grant":
        return Level.FULL if grant else Level.NEEDS_GRANT
    if value == "aggregate":
        return Level.AGGREGATE
    if value == "grant_or_aggregate":
        return Level.FULL if grant else Level.AGGREGATE
    if value == "own_domains":
        return Level.FULL if own_domain else Level.NO
    if value == "readable":
        return Level.READABLE if own_domain else Level.NO
    return {"yes": Level.FULL, "no": Level.NO}[value]


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_the_one_function_matches_the_file_for_every_role(action: str) -> None:
    mine, other = uuid7(), uuid7()
    for grant in (False, True):
        admin = Subject(True, frozenset(), grant)
        for domain in (None, mine):
            assert authorize(admin, action, domain) == expected(
                "platform_admin", action, own_domain=False, grant=grant
            )
    for role in ORG_ROLES:
        held: UUID | None = None if role == "org_admin" else mine
        subject = Subject(False, frozenset({(role, held)}))
        for domain, own in ((None, False), (mine, True), (other, False)):
            assert authorize(subject, action, domain) == expected(role, action, own_domain=own), (
                role,
                domain,
            )
    assert authorize(Subject(False, frozenset()), action, mine) is Level.NO


def test_several_roles_give_the_most_that_any_of_them_gives() -> None:
    a, b = uuid7(), uuid7()
    subject = Subject(False, frozenset({("member", a), ("domain_owner", b)}))
    assert authorize(subject, "document.read", a) is Level.READABLE
    assert authorize(subject, "document.read", b) is Level.FULL
    assert authorize(subject, "release.promote", a) is Level.NO


def test_an_unknown_action_is_an_error_not_a_refusal() -> None:
    with pytest.raises(KeyError):
        authorize(Subject(False, frozenset()), "document.shred")


ACTORS = ["platform_admin", "granted_admin", *ORG_ROLES]


async def actor_user(world: World, tenant: Tenant, actor: str) -> User:
    if actor in ORG_ROLES:
        return tenant.users[actor]
    admin = await world.user(None)
    if actor == "granted_admin":
        await world.grant(tenant, admin)
    return admin


@pytest.mark.parametrize("actor", ACTORS)
async def test_me_lists_exactly_the_permitted_actions(api: Api, world: World, actor: str) -> None:
    tenant = await world.tenant()
    user = await actor_user(world, tenant, actor)
    body = (await api.call("GET", "/me", await api.headers(user))).json()
    role = actor if actor in ORG_ROLES else "platform_admin"

    def permitted(own: bool) -> dict[str, str]:
        levels = {a: expected(role, a, own_domain=own) for a in ACTIONS}
        return {a: level.value for a, level in levels.items() if level is not Level.NO}

    assert body["actions"] == permitted(False)
    domains = {d["domain_id"]: d for d in body["domains"]}
    if role == "platform_admin":
        assert domains == {}
        assert body["organisation"] is None
        return
    visible = {str(tenant.domain)} | ({str(tenant.other_domain)} if role == "org_admin" else set())
    assert set(domains) == visible
    assert domains[str(tenant.domain)]["actions"] == permitted(True)
    if role == "org_admin":
        assert domains[str(tenant.other_domain)]["actions"] == permitted(False)


@dataclass
class Endpoint:
    action: str
    method: str
    # Builds a fresh path and body, so one actor's write can't spoil the next one's.
    build: Callable[[World, Tenant], Awaitable[tuple[str, object]]]
    aggregate_ok: bool = False


def fixed(path: str, body: object = None) -> Callable[[World, Tenant], Awaitable[tuple[str, object]]]:
    async def build(world: World, tenant: Tenant) -> tuple[str, object]:
        org, unique = tenant.org_id, uuid7().hex
        text = (
            json.dumps(body).replace("UNIQUE", unique).replace("MEMBER", str(tenant.users["member"].user_id))
        )
        return path.format(org=org, domain=tenant.domain, other=tenant.other_domain), (
            None if body is None else json.loads(text)
        )

    return build


async def a_group(world: World, tenant: Tenant) -> UUID:
    group = uuid7()
    await world.sql(
        "INSERT INTO groups (org_id, group_id, name) VALUES (:o, :g, :n)",
        o=tenant.org_id,
        g=group,
        n=group.hex,
    )
    return group


def with_group(suffix: str) -> Callable[[World, Tenant], Awaitable[tuple[str, object]]]:
    async def build(world: World, tenant: Tenant) -> tuple[str, object]:
        group = await a_group(world, tenant)
        path = f"/organisations/{tenant.org_id}/groups/{group}{suffix}"
        return path.replace("MEMBER", str(tenant.users["member"].user_id)), None

    return build


async def removable_member(world: World, tenant: Tenant) -> tuple[str, object]:
    user = await world.user(tenant.org_id)
    return f"/organisations/{tenant.org_id}/members/{user.user_id}", None


async def a_removed_member(world: World, tenant: Tenant) -> tuple[str, object]:
    user = await world.user(tenant.org_id)
    await world.sql("UPDATE users SET active = false WHERE user_id = :u", u=user.user_id)
    return f"/organisations/{tenant.org_id}/members/{user.user_id}/reactivate", None


async def removable_role(world: World, tenant: Tenant) -> tuple[str, object]:
    user = await world.user(tenant.org_id)
    await world.role(user, "member", tenant.domain)
    query = f"user_id={user.user_id}&role=member&domain_id={tenant.domain}"
    return f"/organisations/{tenant.org_id}/roles?{query}", None


async def a_new_grant(world: World, tenant: Tenant) -> tuple[str, object]:
    admin = await world.user(None)
    body = {"admin_email": admin.email, "reason": "support", "hours": 1}
    return f"/organisations/{tenant.org_id}/grants", body


async def an_old_grant(world: World, tenant: Tenant) -> tuple[str, object]:
    grant = await world.grant(tenant, await world.user(None))
    return f"/organisations/{tenant.org_id}/grants/{grant}", None


async def a_stored_value(world: World, tenant: Tenant) -> tuple[str, object]:
    await world.sql(
        "INSERT INTO config_values (org_id, key, value) VALUES (:o, 'retrieval.fusion_k', '5') ON CONFLICT DO NOTHING",
        o=tenant.org_id,
    )
    return f"/organisations/{tenant.org_id}/config/retrieval.fusion_k", None


ORG = "/organisations/{org}"
PERSON = {"email": "UNIQUE@example.test", "name": "New", "password": "a long enough password"}
ENDPOINTS = [
    Endpoint(
        "org.create",
        "POST",
        fixed(
            "/organisations",
            {
                "slug": "s-UNIQUE",
                "name": "n",
                "admin_email": "UNIQUE@example.test",
                "admin_name": "a",
                "admin_password": "a long enough password",
            },
        ),
    ),
    Endpoint("org.read_health", "GET", fixed(ORG)),
    Endpoint("org.manage_config", "PATCH", fixed(ORG, {"name": "Renamed"})),
    Endpoint("org.manage_config", "GET", fixed(ORG + "/config")),
    Endpoint("org.manage_config", "PUT", fixed(ORG + "/config/retrieval.fusion_k", {"value": 9})),
    Endpoint("org.manage_config", "DELETE", a_stored_value),
    Endpoint("org.manage_members", "GET", fixed(ORG + "/members")),
    Endpoint("org.manage_members", "POST", fixed(ORG + "/members", PERSON)),
    Endpoint("org.manage_members", "PATCH", fixed(ORG + "/members/MEMBER_ID", {"name": "n"})),
    Endpoint("org.manage_members", "DELETE", removable_member),
    Endpoint("org.manage_members", "POST", a_removed_member),
    Endpoint("org.manage_members", "GET", fixed(ORG + "/roles")),
    Endpoint("org.manage_members", "PUT", fixed(ORG + "/roles", {"user_id": "MEMBER", "role": "org_admin"})),
    Endpoint("org.manage_members", "DELETE", removable_role),
    Endpoint("org.manage_members", "GET", fixed(ORG + "/groups")),
    Endpoint("org.manage_members", "POST", fixed(ORG + "/groups", {"name": "g-UNIQUE"})),
    Endpoint("org.manage_members", "DELETE", with_group("")),
    Endpoint("org.manage_members", "PUT", with_group("/members/MEMBER")),
    Endpoint("org.grant_access", "GET", fixed(ORG + "/grants")),
    Endpoint("org.grant_access", "POST", a_new_grant),
    Endpoint("org.grant_access", "DELETE", an_old_grant),
    Endpoint("org.read_audit_log", "GET", fixed(ORG + "/audit-log")),
    Endpoint("domain.create", "POST", fixed(ORG + "/domains", {"slug": "s-UNIQUE", "name": "n"})),
    Endpoint("domain.read", "GET", fixed(ORG + "/domains/{domain}")),
    Endpoint("domain.read", "GET", fixed(ORG + "/domains/{other}")),
    Endpoint("domain.manage_config", "GET", fixed(ORG + "/domains/{domain}/config")),
    Endpoint("domain.manage_config", "GET", fixed(ORG + "/domains/{other}/config")),
    Endpoint(
        "domain.manage_config",
        "PUT",
        fixed(ORG + "/domains/{domain}/config/retrieval.fusion_k", {"value": 3}),
    ),
    Endpoint(
        "domain.manage_config", "PUT", fixed(ORG + "/domains/{other}/config/retrieval.fusion_k", {"value": 3})
    ),
]


@pytest.mark.parametrize("actor", ACTORS)
async def test_every_endpoint_allows_exactly_what_the_file_allows(api: Api, world: World, actor: str) -> None:
    tenant = await world.tenant()
    headers = await api.headers(await actor_user(world, tenant, actor))
    role = actor if actor in ORG_ROLES else "platform_admin"
    for endpoint in ENDPOINTS:
        path, body = await endpoint.build(world, tenant)
        path = path.replace("MEMBER_ID", str(tenant.users["member"].user_id))
        response = await api.call(endpoint.method, path, headers, body)
        resource = path.split("?")[0]  # a domain named in the query is data, not the thing asked for
        in_domain = str(tenant.domain) in resource
        other_domain = str(tenant.other_domain) in resource
        level = expected(role, endpoint.action, own_domain=in_domain, grant=actor == "granted_admin")
        label = f"{actor} {endpoint.method} {path} -> {response.status_code} {response.text}"
        if level in (Level.FULL, Level.READABLE):
            assert response.status_code in (200, 201, 204), label
            continue
        # A domain the caller can't see is "not found"; anything else they can't do is "forbidden".
        sees_domains = (
            actor == "granted_admin" or role == "org_admin" or (in_domain and role != "platform_admin")
        )
        hidden = (in_domain or other_domain) and not sees_domains
        assert response.status_code == (404 if hidden else 403), label


async def test_every_endpoint_asks_the_one_function_first(
    api: Api, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database also refuses dangerous writes, which would hide a missing check from the test above."""
    tenant = await world.tenant()
    headers = await api.headers(tenant.users["org_admin"])
    platform = await api.headers(await world.user(None))
    asked: list[str] = []
    real = RequestContext.require

    async def spy(
        self: RequestContext, action: str, domain_id: UUID | None = None, *, aggregate: bool = False
    ) -> Level:
        asked.append(action)
        return await real(self, action, domain_id, aggregate=aggregate)

    monkeypatch.setattr(RequestContext, "require", spy)
    for endpoint in ENDPOINTS:
        path, body = await endpoint.build(world, tenant)
        path = path.replace("MEMBER_ID", str(tenant.users["member"].user_id))
        asked.clear()
        who = platform if endpoint.action == "org.create" else headers
        response = await api.call(endpoint.method, path, who, body)
        assert response.status_code < 300, (endpoint.method, path, response.text)
        assert endpoint.action in asked, f"{endpoint.method} {path} didn't check {endpoint.action}"
    for method, path, body in PLATFORM_ONLY[:4]:
        asked.clear()
        assert (await api.call(method, path, platform, body)).status_code < 300, path
        assert [a for a in asked if a.startswith("platform.")], (
            f"{method} {path} asked for no platform action"
        )
    asked.clear()
    assert (await api.call("GET", "/organisations", headers)).status_code == 200
    assert asked == ["org.read_health"]


@pytest.mark.parametrize("actor", ACTORS)
async def test_the_domain_list_holds_only_what_the_caller_may_read(
    api: Api, world: World, actor: str
) -> None:
    tenant = await world.tenant()
    headers = await api.headers(await actor_user(world, tenant, actor))
    response = await api.call("GET", f"/organisations/{tenant.org_id}/domains", headers)
    if actor == "platform_admin":
        assert response.status_code == 403  # numbers only, until the organisation grants access
        return
    everything = actor in ("org_admin", "granted_admin")
    visible = {str(tenant.domain)} | ({str(tenant.other_domain)} if everything else set())
    assert {d["domain_id"] for d in response.json()} == visible


PLATFORM_ONLY = [
    ("GET", "/platform/config", None),
    ("PUT", "/platform/config/retrieval.rerank_passages_in", {"value": 30}),
    ("DELETE", "/platform/config/retrieval.rerank_passages_in", None),
    ("GET", "/platform/audit-log", None),
    ("GET", "/organisations/health", None),
]


@pytest.mark.parametrize("actor", ACTORS)
async def test_platform_wide_routes_are_for_platform_admins(api: Api, world: World, actor: str) -> None:
    tenant = await world.tenant()
    headers = await api.headers(await actor_user(world, tenant, actor))
    for method, path, body in PLATFORM_ONLY:
        response = await api.call(method, path, headers, body)
        wanted = 200 if actor not in ORG_ROLES else 403
        assert response.status_code == wanted, (actor, method, path, response.text)


def test_the_endpoint_table_covers_every_action_the_platform_serves() -> None:
    # The rest belong to documents, questions, traces, evals and releases, which other packages build.
    assert {e.action for e in ENDPOINTS} == {
        "org.create",
        "org.read_health",
        "org.manage_config",
        "org.manage_members",
        "org.grant_access",
        "org.read_audit_log",
        "domain.create",
        "domain.read",
        "domain.manage_config",
    }
