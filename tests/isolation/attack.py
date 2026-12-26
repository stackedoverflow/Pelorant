"""What the attack files share: a neighbour's IDs, IDs that name nothing, and private
organisations for attacks that change things."""

import secrets
import time
from typing import Any
from uuid import uuid7

import httpx
from client import Person, Site, marker
from world import Builder, Org, World, publish, settle


def ids_of(org: Org) -> dict[str, str]:
    """Everything of this organisation that a path or a field can name."""
    document = org.document()
    return {
        "org_id": org.id,
        "domain_id": org.domains["policy"].id,
        "document_id": document.id,
        "version": document.version,
        "page": "1",
        "trace_id": org.traces["owner"],
        "session_id": org.sessions["owner"],
        "release_id": org.domains["policy"].release,
        "job_id": org.jobs[0],
        "user_id": org.users["member"],
        "group_id": org.groups["staff"],
        "set_name": "dev",
        "question_id": org.question_id,
        # The best an attacker could have: what accepting the question really takes.
        "body_sha256": org.question_sha256,
        # Neither organisation has one of these; they stand for an ID that was guessed.
        "grant_id": str(uuid7()),
        "run_id": str(uuid7()),
    }


def nothing(like: dict[str, str]) -> dict[str, str]:
    """IDs of the same shapes that name nothing at all."""
    made = {k: str(uuid7()) for k in like}
    made["release_id"] = secrets.token_hex(len(like["release_id"]) // 2)
    made["version"] = f"v{secrets.token_hex(6)}"
    for same in ("page", "set_name", "body_sha256"):
        made[same] = like[same]
    return made


def same_reply(there: httpx.Response, absent: httpx.Response, where: str) -> None:
    assert (there.status_code, there.content) == (absent.status_code, absent.content), (
        f"{where}: somebody else's object answers {there.status_code} {there.text[:200]!r}, "
        f"a missing one {absent.status_code} {absent.text[:200]!r}"
    )
    assert there.status_code < 500, f"{where}: {there.status_code}, so nothing was checked"
    assert there.status_code >= 400 or not there.content.strip(b"[]{} \n"), f"{where}: {there.status_code}"


def private(site: Site, world: World, key: str, people: tuple[str, ...], groups: tuple[str, ...]) -> Org:
    """An organisation of one test's own, with one published domain. Its changes can't upset others."""
    builder = Builder(site, world)
    site.sign_in(world.operator)
    # Who may see what is only known once it exists, so nothing is checked while it is made.
    checked, site.markers = site.markers, set()
    try:
        org = builder.organisation(f"{key}-{marker('p')}", ("policy",), people)
        owner = org.people["owner"]
        builder.fill(org, "policy", groups)
        settle(site, owner, org.url("policy"))
        publish(site, owner, org, "policy")
        org.words = {name: builder.mark("qx") for name in org.people}
        builder.entitle(org)
    finally:
        site.markers = checked
    return org


def question(org: Org, group: str = "staff", salt: str = "") -> dict[str, Any]:
    return {
        "domain_id": org.domains["policy"].id,
        "question": f"{org.document('policy', group).question} {salt}",
    }


def poll(seconds: float, check: Any) -> Any:
    until = time.monotonic() + seconds
    while True:
        found = check()
        if found or time.monotonic() > until:
            return found
        time.sleep(0.1)


def written(site: Site, person: Person, org: Org, trace_id: str) -> None:
    """A record is written just after its answer ends; wait for it before reading around it."""
    path = f"{org.url('policy')}/traces/{trace_id}"
    assert poll(10, lambda: site.call(person, "GET", path).status_code == 200), f"no record {trace_id}"
