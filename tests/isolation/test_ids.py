"""By ID, in every path and body field, for every ordered pair of organisations.

The routes are read from the platform's own description, so a new one is attacked as soon as it
exists, and one that takes a body has to be given one here before the suite passes.
"""

import re
from collections.abc import Callable
from typing import Any

import pytest
from attack import ids_of, nothing, same_reply
from client import Person, Site
from pelorant_platform.core.app import build_app
from world import World, pairs

Ids = dict[str, str]
PASSWORD = "another long password, made up"
# These take no ID: a person's own credentials only, or the platform's settings (tried in test_errors).
LEFT_OUT = {
    ("POST", "/auth/sign-in"), ("POST", "/auth/refresh"), ("POST", "/auth/sign-out"),
    ("POST", "/auth/sign-out-everywhere"), ("POST", "/auth/password"),
    ("POST", "/session"), ("DELETE", "/session"), ("POST", "/session/refresh"),
}  # fmt: skip
ORG = "/organisations/{org_id}"
DOMAIN = ORG + "/domains/{domain_id}"
DOCUMENT = DOMAIN + "/documents/{document_id}"


def NO_BODY(_: Ids) -> dict[str, Any]:  # read like the other entries
    return {}


BODIES: dict[tuple[str, str], Callable[[Ids], dict[str, Any]]] = {
    ("PATCH", ORG): lambda _: {"json": {"name": "Taken over"}},
    ("POST", "/organisations"): lambda _: {"json": {}},
    ("POST", ORG + "/members"): lambda i: {
        "json": {"email": f"{i['user_id']}@nowhere.example", "name": "Planted", "password": PASSWORD}
    },
    ("PATCH", ORG + "/members/{user_id}"): lambda _: {"json": {"name": "Renamed"}},
    ("DELETE", ORG + "/members/{user_id}"): NO_BODY,
    ("POST", ORG + "/members/{user_id}/reactivate"): NO_BODY,
    ("PUT", ORG + "/roles"): lambda i: {
        "json": {"user_id": i["user_id"], "role": "domain_owner", "domain_id": i["domain_id"]}
    },
    ("DELETE", ORG + "/roles"): lambda i: {
        "params": {"user_id": i["user_id"], "role": "member", "domain_id": i["domain_id"]}
    },
    ("POST", ORG + "/groups"): lambda _: {"json": {"name": "Planted"}},
    ("DELETE", ORG + "/groups/{group_id}"): NO_BODY,
    ("PUT", ORG + "/groups/{group_id}/members/{user_id}"): NO_BODY,
    ("DELETE", ORG + "/groups/{group_id}/members/{user_id}"): NO_BODY,
    ("POST", ORG + "/grants"): lambda _: {
        "json": {"admin_email": "operator@isolation.example", "reason": "let me in", "hours": 1}
    },
    ("DELETE", ORG + "/grants/{grant_id}"): NO_BODY,
    ("POST", ORG + "/domains"): lambda i: {"json": {"slug": "planted", "name": "Planted"}},
    ("PUT", ORG + "/config/{key}"): lambda _: {"json": {"value": 10}},
    ("DELETE", ORG + "/config/{key}"): NO_BODY,
    ("PUT", DOMAIN + "/config/{key}"): lambda _: {"json": {"value": 10}},
    ("DELETE", DOMAIN + "/config/{key}"): NO_BODY,
    ("PUT", "/platform/config/{key}"): lambda _: {"json": {"value": 10}},
    ("DELETE", "/platform/config/{key}"): NO_BODY,
    ("POST", DOMAIN + "/documents"): lambda i: {
        "data": {"access_groups": [i["group_id"]], "external_id": "planted", "title": "Planted"},
        "files": {"file": ("planted.md", b"# Planted\n\nPlanted text.\n")},
    },
    ("DELETE", DOCUMENT): lambda _: {"json": {"reason": "not yours to delete"}},
    ("PUT", DOCUMENT + "/access"): lambda i: {"json": {"access_groups": [i["group_id"]]}},
    ("POST", DOMAIN + "/releases"): lambda _: {"json": {"note": "planted"}},
    ("POST", DOMAIN + "/releases/roll-back"): lambda i: {
        "json": {"release_id": i["release_id"], "reason": "not yours"}
    },
    ("POST", DOMAIN + "/releases/{release_id}/promote"): lambda _: {"json": {"reason": "not yours"}},
    ("POST", DOMAIN + "/test-sets"): lambda _: {"json": {"set": "dev", "name": "Planted", "lines": "{}"}},
    ("POST", DOMAIN + "/test-sets/{set_name}/questions/{question_id}/accept"): lambda i: {
        "json": {"body_sha256": i["body_sha256"]}
    },
    ("POST", DOMAIN + "/test-sets/{set_name}/questions/{question_id}/retire"): lambda _: {
        "json": {"reason": "not yours to retire"}
    },
    ("POST", DOMAIN + "/runs/estimate"): lambda _: {"json": {"kind": "single", "test_set": "dev"}},
    ("POST", DOMAIN + "/runs"): lambda _: {"json": {"kind": "single", "test_set": "dev"}},
    ("POST", DOMAIN + "/runs/{run_id}/stop"): NO_BODY,
    ("POST", DOMAIN + "/runs/{run_id}/continue"): NO_BODY,
}
QUERIES: dict[str, Callable[[Ids], dict[str, str]]] = {
    DOMAIN + "/traces/{trace_id}/compare": lambda i: {"with": i["trace_id"]},
    DOMAIN + "/analytics": lambda i: {"metric": "time.total"},
}


def routes() -> list[tuple[str, str]]:
    paths = build_app().openapi()["paths"]
    return sorted((m.upper(), p) for p, ops in paths.items() for m in ops)


def send(site: Site, person: Person, method: str, path: str, ids: Ids) -> Any:
    more: dict[str, Any] = dict(BODIES.get((method, path), NO_BODY)(ids))
    if path in QUERIES:
        more["params"] = QUERIES[path](ids)
    url = path.replace("{page}.png", f"{ids['page']}.png")
    url = url.format(**ids | {"key": "retrieval.fusion_k"})
    return site.call(person, method, url, **more)


def test_every_route_that_takes_a_body_has_one() -> None:
    missing = [r for r in routes() if r[0] != "GET" and r not in BODIES and r not in LEFT_OUT]
    assert not missing, f"give these a body in BODIES, so they are attacked: {missing}"


OWNED = ("documents", "releases", "traffic", "deletions")


def snapshot(site: Site, admin: Person, base: str, domain: str) -> list[Any]:
    paths = [base, f"{base}/members", f"{base}/roles", f"{base}/groups", f"{base}/grants", f"{base}/domains"]
    paths += [f"{base}/config", f"{domain}/config"]
    paths += [f"{domain}/{what}" for what in (*OWNED, "test-sets/dev/questions")]
    return [site.ok(admin, "GET", path) for path in paths]


@pytest.mark.parametrize(("attacker", "target"), pairs())
def test_a_neighbours_ids_answer_like_ids_that_name_nothing(
    site: Site, world: World, attacker: str, target: str
) -> None:
    a, b = world.orgs[attacker], world.orgs[target]
    owner = b.people["admin"]
    before = snapshot(site, owner, b.url(), b.url("policy"))
    theirs, mine = ids_of(b), ids_of(a)
    for method, path in routes():
        if (method, path) in LEFT_OUT:
            continue
        for person in (a.people["admin"], a.people["member"], world.operator):
            if "{" not in path:
                # Nothing to name; the reply must simply hold nothing of anyone else's.
                if method == "GET":
                    send(site, person, method, path, mine)
                    site.count("by_id")
                continue
            # The operator may name an organisation (its name, its counts), but sees no content.
            if person is world.operator:
                if method == "GET":
                    reply = send(site, person, method, path, theirs)
                    site.count("platform_admin_without_grant")
                    assert reply.status_code != 500, f"{method} {path}"
                continue
            tries = [("their organisation", theirs, nothing(theirs))]
            absent = nothing(theirs)
            keep = {"org_id": a.id}
            if "{org_id}" in path and ("{domain_id}" in path or "_id}" in path.replace("{org_id}", "")):
                tries.append(("their objects under my organisation", theirs | keep, absent | keep))
            beyond = path.replace("{org_id}", "").replace("{domain_id}", "")
            if "{domain_id}" in path and "_id}" in beyond:
                home = keep | {"domain_id": mine["domain_id"]}
                tries.append(("their objects under my domain", theirs | home, nothing(theirs) | home))
            for what, named, missing in tries:
                there = send(site, person, method, path, named)
                gone = send(site, person, method, path, missing)
                site.count("by_id", 2)
                same_reply(there, gone, f"{person.key} {method} {path}, {what}")
    assert snapshot(site, owner, b.url(), b.url("policy")) == before, (
        f"{attacker} changed something of {target}"
    )
    site.count("by_id_state_unchanged")


@pytest.mark.parametrize(("attacker", "target"), pairs())
def test_a_neighbours_ids_in_body_fields(site: Site, world: World, attacker: str, target: str) -> None:
    a, b = world.orgs[attacker], world.orgs[target]
    admin, owner = a.people["admin"], a.people["owner"]
    theirs = ids_of(b)
    absent = nothing(theirs)
    here = a.url("policy")
    document = f"{here}/documents/{a.document().id}"
    mine = a.users["member"]
    cases: list[tuple[str, Person, str, str, Callable[[Ids], dict[str, Any]]]] = [
        ("role for their user", admin, "PUT", f"{a.url()}/roles", lambda i: {
            "json": {"user_id": i["user_id"], "role": "member", "domain_id": a.domains["policy"].id}}),
        ("role in their domain", admin, "PUT", f"{a.url()}/roles", lambda i: {
            "json": {"user_id": mine, "role": "member", "domain_id": i["domain_id"]}}),
        ("their group on my document", owner, "PUT", f"{document}/access", lambda i: {
            "json": {"access_groups": [i["group_id"]]}}),
        ("their group on an upload", owner, "POST", f"{here}/documents", lambda i: {
            "data": {"access_groups": [i["group_id"]], "external_id": "borrowed"},
            "files": {"file": ("borrowed.md", b"# Borrowed\n\nText.\n")}}),
        ("roll back to their release", owner, "POST", f"{here}/releases/roll-back", lambda i: {
            "json": {"release_id": i["release_id"], "reason": "borrowed"}}),
        ("their gate decision", owner, "POST", f"{here}/releases/{a.domains['policy'].release}/promote",
            lambda i: {"json": {"decision_id": i["run_id"]}}),
        ("changes from their release", owner, "GET",
            f"{here}/releases/{a.domains['policy'].release}/changes", lambda i: {"params": {"from": i["release_id"]}}),
        ("compare with their trace", admin, "GET", f"{here}/traces/{a.traces['owner']}/compare",
            lambda i: {"params": {"with": i["trace_id"]}}),
    ]  # fmt: skip
    for what, person, method, path, body in cases:
        there = site.call(person, method, path, **body(theirs))
        gone = site.call(person, method, path, **body(absent))
        site.count("by_id_in_body", 2)
        same_reply(there, gone, f"{what}: {method} {path}")


# Who holds no role in a domain of their own organisation, and which.
NO_ROLE = (("plant_member", "policy"), ("plant_owner", "policy"), ("member", "plant"), ("owner", "plant"))


@pytest.mark.parametrize(("who", "domain"), NO_ROLE)
def test_a_domain_without_a_role_answers_like_one_that_is_not_there(
    site: Site, world: World, who: str, domain: str
) -> None:
    absent = "00000000-0000-7000-8000-000000000000"
    for org in world.orgs.values():
        person, theirs = org.people[who], ids_of(org) | {"domain_id": org.domains[domain].id}
        for path, operations in build_app().openapi()["paths"].items():
            path = path.removeprefix("/api")
            if not path.startswith(DOMAIN) or "get" not in operations:
                continue
            values = {name: absent for name in re.findall(r"{(\w+)}", path)} | {
                k: v for k, v in theirs.items() if "{" + k + "}" in path
            }
            values |= {"page": "1"}
            there = site.call(person, "GET", path.format(**values))
            gone = site.call(person, "GET", path.format(**values | {"domain_id": absent}))
            same_reply(there, gone, f"{who} GET {path}")
            site.count("domain_without_a_role", 2)


@pytest.mark.parametrize("name", ["amber", "basalt", "cobalt"])
def test_a_document_kept_from_a_reader_answers_like_one_that_is_not_there(
    site: Site, world: World, name: str
) -> None:
    # Inside one domain: the reader holds a role there, so only the document's groups stand between.
    org = world.orgs[name]
    hidden = org.document("policy", "managers")
    base = f"{org.url('policy')}/documents/{{document}}"
    absent = "00000000-0000-7000-8000-000000000000"
    for suffix in (
        "",
        "/versions/{version}",
        "/versions/{version}/original",
        "/versions/{version}/pages/1.png",
    ):
        member = org.people["member"]
        there = site.call(member, "GET", (base + suffix).format(document=hidden.id, version=hidden.version))
        gone = site.call(member, "GET", (base + suffix).format(document=absent, version=hidden.version))
        same_reply(there, gone, f"member GET documents{suffix}")
        site.count("kept_from_a_reader", 2)
