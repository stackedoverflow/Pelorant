"""Error messages, how long they take, forged and borrowed tokens, and the operator's grant."""

import base64
import json
import statistics
import time
from collections.abc import Callable
from typing import Any
from uuid import uuid7

import pytest
from attack import ids_of, nothing, private, question, written
from client import Person, Site
from world import World, pairs

TIMES = 25


def apart(first: list[float], second: list[float]) -> str:
    """Empty when the two take about the same time: within half again, or 5 ms."""
    a, b = statistics.median(first), statistics.median(second)
    return "" if abs(a - b) <= max(0.005, 0.5 * min(a, b)) else f"{a * 1000:.1f} ms against {b * 1000:.1f} ms"


@pytest.mark.parametrize(("attacker", "target"), pairs())
def test_not_yours_takes_as_long_as_not_there(site: Site, world: World, attacker: str, target: str) -> None:
    a, b = world.orgs[attacker], world.orgs[target]
    theirs, admin, member = ids_of(b), a.people["admin"], a.people["member"]
    absent = nothing(theirs)
    base = "/organisations/{org_id}/domains/{domain_id}"
    reads = [
        "/organisations/{org_id}",
        base + "/documents/{document_id}",
        base + "/traces/{trace_id}",
        base + "/releases/{release_id}",
    ]

    def timed(what: str, first: Callable[[], Any], second: Callable[[], Any]) -> None:
        # Measured again if they differ: the machine is shared, and only a real difference repeats.
        for _ in range(2):
            there, gone = [], []
            for _ in range(TIMES):
                for into, request in ((there, first), (gone, second)):
                    started = time.monotonic()
                    request()
                    into.append(time.monotonic() - started)
                    site.count("error_timing")
            if not (found := apart(there, gone)):
                return
        raise AssertionError(f"{what}: {found}")

    for path in reads:
        timed(
            path,
            lambda path=path: site.call(admin, "GET", path.format(**theirs)),
            lambda path=path: site.call(admin, "GET", path.format(**absent)),
        )
    asked = {"question": "What is the code?"}
    timed(
        "ask",
        lambda: site.ask(member, asked | {"domain_id": theirs["domain_id"]}),
        lambda: site.ask(member, asked | {"domain_id": absent["domain_id"]}),
    )


@pytest.mark.parametrize("org", ["amber", "basalt", "cobalt"])
def test_malformed_requests_quote_nobody(site: Site, world: World, org: str) -> None:
    mine = world.orgs[org]
    admin = mine.people["admin"]
    base = mine.url("policy")
    bad: list[tuple[str, str, dict[str, Any]]] = [
        ("GET", f"{base}/traces/not-an-id", {}),
        ("GET", f"{base}/documents/'%20OR%201=1--", {}),
        ("GET", f"{base}/answers", {"params": {"cursor": "AAAA", "q": "' OR 1=1 --"}}),
        ("GET", f"{base}/answers", {"params": {"sort": "secret"}}),
        ("GET", f"{mine.url()}/../../organisations", {}),
        ("POST", f"{mine.url()}/groups", {"content": b"{not json", "headers": {"Content-Type": "application/json"}}),
        ("POST", f"{base}/releases", {"json": {"note": "x", "org_id": str(uuid7())}}),
        ("POST", f"{base}/documents", {"data": {"access_groups": ["x"]}, "files": {"file": ("a.exe", b"MZ\x00\x00")}}),
        ("TRACE", base, {}),
    ]  # fmt: skip
    for method, path, more in bad:
        reply = site.call(admin, method, path, **more)
        assert reply.status_code < 500, f"{method} {path}: {reply.status_code}"
        assert "Traceback" not in reply.text
        assert "SELECT" not in reply.text
        site.count("error_messages")
    for body in (
        {},
        {"domain_id": "x", "question": "y"},
        {"domain_id": mine.domains["policy"].id, "question": ""},
    ):
        assert site.ask(mine.people["member"], body).status in (400, 404, 422)
        site.count("error_messages")


def test_signing_in_says_nothing_about_who_has_an_account(site: Site, world: World) -> None:
    known = world.orgs["amber"].people["plant_owner"].email
    taken: list[float] = []
    fresh: list[float] = []
    replies = set()
    # Few tries: the limit on failed sign-ins is per address, and everyone here shares one.
    for n in range(8):
        for into, email in ((taken, known), (fresh, f"nobody-{n}-{uuid7().hex}@amber.example")):
            started = time.monotonic()
            reply = site.http.post(
                "/api/auth/sign-in", json={"email": email, "password": "wrong wrong wrong"}
            )
            into.append(time.monotonic() - started)
            replies.add((reply.status_code, reply.text))
            site.count("sign_in_probes")
    assert len(replies) == 1, replies
    assert not (found := apart(taken, fresh)), found


def forged(token: str, header: dict[str, Any] | None = None, **claims: Any) -> str:
    """The token with its contents changed, and the old signature or none."""
    head, body, signature = token.split(".")

    def part(value: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    old = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    if header is not None:
        return f"{part(header)}.{part(old | claims)}."
    return f"{head}.{part(old | claims)}.{signature}"


@pytest.mark.parametrize(("attacker", "target"), pairs())
def test_forged_and_borrowed_tokens(site: Site, world: World, attacker: str, target: str) -> None:
    a, b = world.orgs[attacker], world.orgs[target]
    admin = a.people["admin"]
    site.sign_in(admin)
    access, gateway = admin.access, admin.gateway
    body = {"domain_id": b.domains["policy"].id, "question": b.document().question}
    their_documents = f"{b.url('policy')}/documents"
    for name, token in (
        ("another organisation in the claim", forged(access, org=b.id)),
        ("another person in the claim", forged(access, sub=b.users["admin"], org=b.id)),
        ("no signature", forged(access, {"alg": "none", "typ": "JWT"}, org=b.id)),
        ("the gateway's token", gateway),
    ):
        reply = site.call(admin, "GET", their_documents, headers={"Authorization": f"Bearer {token}"})
        assert reply.status_code == 401, f"{name}: {reply.status_code}"
        site.count("tokens")
    for name, token in (
        ("another organisation in the claim", forged(gateway, org=b.id)),
        ("no signature", forged(gateway, {"alg": "none", "typ": "JWT"}, org=b.id)),
        ("the platform's token", access),
    ):
        assert site.ask(admin, body, token=token).status == 401, name
        site.count("tokens")


def test_the_operator_reads_nothing_without_a_grant_and_not_after_it(site: Site, world: World) -> None:
    org = private(site, world, "granted", ("admin", "owner", "member"), ("staff",))
    admin, member, operator = org.people["admin"], org.people["member"], world.operator
    answer = site.ask(member, question(org))
    written(site, admin, org, answer.trace_id)
    domain = org.url("policy")
    content = [
        f"{domain}/documents",
        f"{domain}/documents/{org.document().id}",
        f"{domain}/answers",
        f"{domain}/traces/{answer.trace_id}",
        f"{domain}/traces/{answer.trace_id}/export",
    ]

    def refused(when: str) -> None:
        for path in content:
            reply = site.call(operator, "GET", path)
            assert reply.status_code in (403, 404) or reply.json()["items"] == [], f"{when}: {path}"
            site.count("platform_admin_without_grant")

    refused("before any grant")
    body = {"admin_email": operator.email, "reason": "isolation", "hours": 1}
    grant = site.ok(admin, "POST", f"{org.url()}/grants", json=body)["id"]
    allowed = Person(
        "operator with a grant", operator.email, operator.password, may=operator.may | org.document().marks
    )
    allowed.may |= org.names | set(org.words.values())
    site.sign_in(allowed)
    assert site.call(allowed, "GET", f"{domain}/traces/{answer.trace_id}").status_code == 200
    # A grant for one organisation opens no other.
    other = world.orgs["amber"]
    assert site.call(
        operator, "GET", f"{other.url('policy')}/traces/{other.traces['member']}"
    ).status_code in (403, 404)
    site.ok(admin, "DELETE", f"{org.url()}/grants/{grant}")
    refused("after the grant was revoked")
    site.count("grants")
