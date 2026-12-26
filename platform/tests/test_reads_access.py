"""Every read endpoint, attacked across organisations and across groups. Traces come from the real
gateway; only the model is stubbed (stubbed models)."""

import json
from typing import Any
from uuid import UUID, uuid7

import httpx
import pytest
from pelorant_platform.files.store import ObjectStore
from pelorant_platform.reads import api as reads
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.reads_copies import copy
from tests.reads_stack import Organisation, Publisher

SALARY = "What is the salary band for a manager?"
_D = "/organisations/{org_id}/domains/{domain_id}"
# Every route the read API has. A route added without a line here fails the first test.
ROUTES = {
    "/organisations/{org_id}/overview": "",
    "/organisations/{org_id}/models": "",
    f"{_D}/answers": "",
    f"{_D}/traces/{{trace_id}}": "",
    f"{_D}/traces/{{trace_id}}/compare": "?with={trace_id}",
    f"{_D}/traces/{{trace_id}}/export": "",
    f"{_D}/analytics": "?metric=time.total",
    f"{_D}/runs": "",
    f"{_D}/runs/{{run_id}}": "",
    f"{_D}/runs/{{run_id}}/questions": "",
    f"{_D}/runs/{{run_id}}/refusal-line": "",
}
# What a path names, so someone else's ID can be put in its place.
NAMED = ("{domain_id}", "{trace_id}", "{run_id}")


class Site:
    """One organisation with a trace that cites a managers' document, and a finished run."""

    def __init__(self, org: Organisation, staff_trace: str, secret_trace: str, run_id: UUID) -> None:
        self.org = org
        self.ids = {
            "{org_id}": str(org.tenant.org_id),
            "{domain_id}": str(org.tenant.domain),
            "{trace_id}": secret_trace,
            "{run_id}": str(run_id),
        }
        self.staff_trace = staff_trace
        self.secret_trace = secret_trace

    def url(self, route: str, **swap: str) -> str:
        url = route + ROUTES[route]
        for name, value in self.ids.items():
            url = url.replace(name, swap.get(name.strip("{}"), value))
        return url


async def site(reader: Publisher) -> Site:
    org = await reader.organisation()
    staff = await reader.ask(org, "member", "How many weeks of parental leave do staff get?")
    secret = await reader.ask(org, "manager", SALARY)
    run_id = uuid7()
    report = {"rows": [], "names": {"organisation": "o"}}
    record = {"data": "measured", "started_at": "2026-12-25T00:00:00Z", "cost_nano": 0}
    engine = create_async_engine(reader.world.settings.owner_url(), poolclass=NullPool)
    async with engine.connect() as conn:
        files = await ObjectStore(reader.world.settings).for_org(conn, org.tenant.org_id)
    await engine.dispose()
    snapshot = json.dumps([{"question_id": "secret", "key": {"type": "number"}}]).encode()
    await reader.world.sql(
        "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, live_release, test_set, test_set_version, "
        "record, config, report) VALUES (:o, :r, :d, 'single', 'complete', :live, 'dev', :version, "
        "CAST(:record AS jsonb), '{\"seed\": 1}', CAST(:report AS jsonb))",
        live=org.release_id,
        version=(await files.put("artifact", snapshot)).rsplit("/", 1)[1],
        o=org.tenant.org_id,
        r=run_id,
        d=org.tenant.domain,
        record=json.dumps(record),
        report=json.dumps(report),
    )
    evaluated = await copy(reader.world, secret, kind="eval", run_id=str(run_id))
    body = {"text": "SECRET-QUESTION salary?", "key": {"type": "number", "value": "90000", "unit": None}}
    await reader.world.sql(
        "INSERT INTO test_questions (org_id, domain_id, question_id, set_name, unit_id, body, origin, documents) "
        "VALUES (:o, :d, 'secret', 'dev', 'u', CAST(:b AS jsonb), 'generated', :docs)",
        o=org.tenant.org_id,
        d=org.tenant.domain,
        b=json.dumps(body),
        docs=[org.documents["Salary bands"].document_id],
    )
    await reader.world.sql(
        "INSERT INTO question_results (org_id, run_id, question_id, release_role, unit_id, unit_order, trace_id, "
        "scores, groups) VALUES (:o, :r, 'secret', 'live', 'u', 0, :t, CAST(:s AS jsonb), '{}')",
        o=org.tenant.org_id,
        r=run_id,
        t=UUID(evaluated),
        s=json.dumps({"answer.correct": 1}),
    )
    return Site(org, staff, secret, run_id)


async def ask_for(reader: Publisher, url: str, headers: dict[str, str]) -> httpx.Response:
    return await reader.api.call("GET", url, headers)


def test_every_read_route_is_attacked_here() -> None:
    assert {r.path for r in reads.router.routes} == set(ROUTES)  # type: ignore[attr-defined]


async def test_another_organisation_finds_nothing_stubbed_models(reader: Publisher) -> None:
    ours, theirs = await site(reader), await site(reader)
    headers = await reader.api.headers(theirs.org.user("org_admin"))
    for route in ROUTES:
        nothing = await ask_for(reader, f"/organisations/{uuid7()}/overview", headers)
        assert nothing.status_code == 404
        # Their organisation, named by us: the same answer as one that doesn't exist.
        reply = await ask_for(reader, ours.url(route), headers)
        assert (reply.status_code, reply.json()) == (404, nothing.json()), route
        # Our organisation in the path, their domain, trace or run after it.
        for name in NAMED:
            if name not in route + ROUTES[route]:
                continue
            swap = {name.strip("{}"): ours.ids[name]}
            reply = await ask_for(reader, theirs.url(route, **swap), headers)
            assert (reply.status_code, reply.json()) == (404, nothing.json()), (route, name)
        assert (await ask_for(reader, ours.url(route), {})).status_code == 401, route
    # And nothing of theirs leaks into our own lists.
    listed = await ask_for(reader, theirs.url(f"{_D}/answers"), headers)
    assert {r["trace_id"] for r in listed.json()["items"]}.isdisjoint({ours.staff_trace, ours.secret_trace})
    mine = await ask_for(
        reader, theirs.url(f"{_D}/traces/{{trace_id}}/compare", trace_id=theirs.staff_trace), headers
    )
    assert mine.status_code == 200


# Status per route for each caller, in the order of ROUTES. The trace named is the manager's.
EXPECTED: dict[str, tuple[int, ...]] = {
    #                     over mod answers trace compare export analytics runs run questions line
    "org_admin": (200, 200, 200, 200, 200, 200, 200, 200, 200, 200, 200),
    "domain_owner": (200, 403, 200, 200, 200, 200, 200, 200, 200, 200, 200),
    # Not a manager, so the trace that used the managers' document is not there.
    "reviewer": (200, 403, 200, 404, 404, 403, 200, 200, 200, 200, 200),
    "member": (200, 403, 200, 404, 404, 403, 403, 403, 403, 403, 403),
    "manager": (200, 403, 200, 200, 200, 403, 403, 403, 403, 403, 403),
    # Without a grant the database shows no domain at all, so there is nothing to refuse.
    "platform_admin": (403, 200, 404, 404, 404, 404, 404, 404, 404, 404, 404),
    "granted_admin": (200, 200, 200, 200, 200, 200, 200, 200, 200, 200, 200),
}


@pytest.mark.parametrize("actor", sorted(EXPECTED))
async def test_each_role_reads_only_what_it_may_stubbed_models(reader: Publisher, actor: str) -> None:
    found = await site(reader)
    if actor.endswith("admin") and actor != "org_admin":
        person = await reader.world.user(None)
        if actor == "granted_admin":
            await reader.world.grant(found.org.tenant, person)
    else:
        person = found.org.user(actor)
    headers = await reader.api.headers(person)
    seen: list[str] = []
    statuses = []
    for route in ROUTES:
        reply = await ask_for(reader, found.url(route), headers)
        statuses.append(reply.status_code)
        seen.append(reply.text)
    assert dict(zip(ROUTES, statuses, strict=True)) == dict(zip(ROUTES, EXPECTED[actor], strict=True))

    everything = "".join(seen)
    may_read_salary = actor in ("org_admin", "domain_owner", "manager", "granted_admin")
    if not may_read_salary:
        # No text, title, ID or question that comes from the managers' document, on any endpoint.
        secret = found.org.documents["Salary bands"]
        for private in (
            secret.text,
            "salary band",
            "Salary bands",
            secret.chunk_id,
            "SECRET-QUESTION",
            found.secret_trace,
        ):
            assert private not in everything, private
    elif actor != "manager":
        assert "SECRET-QUESTION" in everything
    if actor == "granted_admin":
        used = await reader.world.sql(
            "SELECT 1 FROM audit_log WHERE org_id = :o AND action = 'grant.use'", o=found.org.tenant.org_id
        )
        assert used


async def test_a_member_sees_only_their_own_and_a_search_cannot_reach_further_stubbed_models(
    reader: Publisher,
) -> None:
    found = await site(reader)
    org = found.org

    async def listed(role: str, query: str = "") -> Any:
        reply = await ask_for(reader, f"{org.base}/answers?{query}", await reader.api.headers(org.user(role)))
        assert reply.status_code == 200, reply.text
        return reply.json()

    assert [r["trace_id"] for r in (await listed("member"))["items"]] == [found.staff_trace]
    for role in ("member", "reviewer"):
        for query in ("q=salary", "q=90000", f"document={org.documents['Salary bands'].document_id}"):
            page = await listed(role, query)
            assert page["items"] == [] if role == "member" else found.secret_trace not in json.dumps(page), (
                role,
                query,
            )
    assert (await listed("reviewer"))["total"] == 1
    assert (await listed("org_admin"))["total"] == 3

    # Losing the group takes away the person's own earlier answer about it, at once.
    headers = await reader.api.headers(org.user("manager"))
    url = f"{org.base}/traces/{found.secret_trace}"
    assert (await ask_for(reader, url, headers)).status_code == 200
    await reader.world.sql(
        "DELETE FROM group_members WHERE org_id = :o AND group_id = :g", o=org.tenant.org_id, g=org.managers
    )
    assert (await ask_for(reader, url, headers)).status_code == 404
    assert (await listed("manager"))["items"] == []


async def test_a_trace_of_another_domain_is_not_found_under_this_one_stubbed_models(
    reader: Publisher,
) -> None:
    found = await site(reader)
    headers = await reader.api.headers(found.org.user("org_admin"))
    other = str(found.org.tenant.other_domain)
    for route in ROUTES:
        if "{trace_id}" not in route and "{run_id}" not in route:
            continue
        reply = await ask_for(reader, found.url(route, domain_id=other), headers)
        assert reply.status_code == 404, route
    # Someone with a role only in the first domain can't see the second at all.
    for role in ("domain_owner", "reviewer", "member"):
        headers = await reader.api.headers(found.org.user(role))
        for path in ("answers", "analytics?metric=time.total", "runs"):
            url = f"/organisations/{found.org.tenant.org_id}/domains/{other}/{path}"
            assert (await ask_for(reader, url, headers)).status_code == 404, (role, path)
