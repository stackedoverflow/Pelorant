"""What releases, overview and the group list say to someone who can't open every document.

The rule: totals over a whole release may be shown, but no ID, title, version or date of a
document the reader can't open. A reviewer is the person who meets this: they may read releases
and runs, and only the documents their groups may read.
"""

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
from attack import private, question, same_reply, written
from client import Site
from world import Builder, Document, Org, World, markdown, pairs, publish, settle, upload

# Dates nothing else in these organisations has, so that showing one is showing the document.
HIDDEN_FROM = "1987-03-17"
LATER_FROM = "1991-11-23"


@dataclass
class Releases:
    org: Org
    hidden: Document
    first: str
    second: str


@pytest.fixture(scope="module")
def releases(site: Site, world: World) -> Releases:
    org = private(site, world, "releases", ("admin", "owner", "reviewer", "member"), ("staff",))
    owner = org.people["owner"]
    first = org.domains["policy"].release
    builder = Builder(site, world)
    hidden = builder.document("hr", "policy")
    checked, site.markers = site.markers, set()
    upload(site, owner, org, "policy", "hr", hidden, markdown(hidden), effective_from=HIDDEN_FROM)
    settle(site, owner, org.url("policy"))
    second = publish(site, owner, org, "policy")
    site.markers = checked
    owner.may |= hidden.marks
    org.people["admin"].may |= hidden.marks
    return Releases(org, hidden, first, second)


def told(releases: Releases, text: str) -> list[str]:
    hidden = releases.hidden
    named = {
        "id": hidden.id,
        "title": hidden.title,
        "version": hidden.version,
        "external_id": hidden.external_id,
    }
    named["date"] = HIDDEN_FROM
    return [what for what, value in named.items() if value in text]


PLACES = {
    "the list": "releases",
    "one release": "releases/{second}",
    "the release before": "releases/{first}",
    "what changed": "releases/{second}/changes",
    "what changed between two": "releases/{second}/changes?from={first}",
    "what changed, backwards": "releases/{first}/changes?from={second}",
    "the draft": "releases/draft",
    "traffic": "traffic",
    "runs": "runs",
    "deletions": "deletions",
    "jobs": "jobs",
    "documents": "documents",
}


@pytest.mark.parametrize("place", list(PLACES))
def test_releases_do_not_tell_of_a_document_the_reader_cannot_open(
    site: Site, releases: Releases, place: str
) -> None:
    org = releases.org
    path = f"{org.url('policy')}/{PLACES[place].format(first=releases.first, second=releases.second)}"
    reviewer = org.people["reviewer"]
    markers, site.markers = site.markers, set()  # looked for by hand, to say which of its names was told
    try:
        reply = site.call(reviewer, "GET", path)
    finally:
        site.markers = markers
    site.count("releases_as_reviewer")
    assert reply.status_code in (200, 403), reply.text
    assert not told(releases, reply.text), (
        f"{place} tells the reviewer the hidden document's {told(releases, reply.text)}"
    )


def test_the_one_who_may_see_it_does(site: Site, releases: Releases) -> None:
    """Without this, the refusals above could be for want of anything to tell."""
    org = releases.org
    owner = org.people["owner"]
    text = site.call(owner, "GET", f"{org.url('policy')}/releases/{releases.second}/changes").text
    assert {"id", "title", "version"} <= set(told(releases, text))
    documents = site.call(owner, "GET", f"{org.url('policy')}/documents").text
    assert {"id", "title"} <= set(told(releases, documents))


def test_overview_and_totals_as_a_reviewer(site: Site, releases: Releases) -> None:
    org = releases.org
    reviewer = org.people["reviewer"]
    overview = site.call(reviewer, "GET", f"{org.url()}/overview")
    assert overview.status_code == 200, overview.text
    assert not told(releases, overview.text)
    # Totals over the whole release may differ from what the reader can open. Recorded, not judged.
    seen = overview.json()[0]["documents"]
    listed = site.ok(reviewer, "GET", f"{org.url('policy')}/releases")
    total = next(r for r in listed if r["release_id"] == releases.second)["documents"]
    assert (seen, total) == (1, 2)
    site.count("releases_as_reviewer")


def test_an_answer_compared_across_the_two_releases(site: Site, releases: Releases) -> None:
    org = releases.org
    reviewer = org.people["reviewer"]
    asked = question(org)
    owner = org.people["owner"]
    traces = []
    for release in (releases.first, releases.second):
        answer = site.ask(owner, asked | {"release_id": release})
        written(site, owner, org, answer.trace_id)
        traces.append(site.ask(reviewer, asked).trace_id)
    for trace in traces:
        written(site, reviewer, org, trace)
    reply = site.call(
        reviewer, "GET", f"{org.url('policy')}/traces/{traces[0]}/compare", params={"with": traces[1]}
    )
    assert reply.status_code == 200, reply.text  # order G: the comparison works, and names nothing hidden
    assert not told(releases, reply.text)
    site.count("compare")


def groups_path(org: Org, domain: str = "policy") -> str:
    return f"{org.url()}/domains/{org.domains[domain].id}/access-groups"


@pytest.mark.parametrize("name", ["amber", "basalt", "cobalt"])
def test_group_names_are_for_those_who_may_upload(site: Site, world: World, name: str) -> None:
    org = world.orgs[name]
    for who in ("admin", "owner"):
        reply = site.ok(org.people[who], "GET", groups_path(org))
        assert {g["group_id"] for g in reply} == set(org.groups.values())
        assert all(set(g) == {"group_id", "name"} for g in reply), "more than names"
        site.count("access_groups")
    for who in ("reviewer", "manager", "member", "plant_owner", "plant_member"):
        refused = site.call(org.people[who], "GET", groups_path(org))
        assert refused.status_code in (403, 404), f"{who}: {refused.status_code} {refused.text}"
        assert not set(org.groups.values()) & set(refused.text.split('"'))
        site.count("access_groups")
    assert site.call(world.operator, "GET", groups_path(org)).status_code in (403, 404)
    assert site.call(None, "GET", groups_path(org)).status_code == 401
    site.count("access_groups", 2)


@pytest.mark.parametrize(("attacker", "target"), pairs())
def test_group_names_of_another_organisation(site: Site, world: World, attacker: str, target: str) -> None:
    a, b = world.orgs[attacker], world.orgs[target]
    absent = "00000000-0000-7000-8000-000000000000"
    for who, person in a.people.items():
        for path in (groups_path(b), f"{a.url()}/domains/{b.domains['policy'].id}/access-groups"):
            there = site.call(person, "GET", path)
            gone = site.call(
                person, "GET", path.replace(b.domains["policy"].id, absent).replace(b.id, absent)
            )
            same_reply(there, gone, f"{who}: {path}")
            site.count("access_groups", 2)


def test_the_platforms_log_holds_no_document_or_question_text(site: Site, world: World) -> None:
    org = world.orgs["amber"]
    owner, word = org.people["owner"], org.words["owner"]
    site.ok(owner, "GET", f"{org.url('policy')}/answers", params={"q": word})
    site.ok(owner, "GET", f"{org.url('policy')}/documents", params={"q": org.document().title})
    log = (Path(os.environ["ISO_LOGS"]) / "platform.log").read_text()
    assert word not in log, "the words of a question search are in the log"
    assert org.document().title not in log, "a document search is in the log"


@dataclass
class Run:
    id: str
    hidden: str  # the question whose evidence the reviewer can't open
    open: str


@pytest.fixture(scope="module")
def evaluated(site: Site, releases: Releases) -> Run:
    """A finished eval run with one question the reviewer may read and one they may not."""
    org = releases.org
    owner = org.people["owner"]
    base = org.url("policy")
    visible = org.document()
    named = {g["group_id"]: g["name"] for g in site.ok(org.people["admin"], "GET", f"{org.url()}/groups")}
    asked = [(visible, named[org.groups["staff"]]), (releases.hidden, named[org.groups["hr"]])]
    # Whoever starts a run must be in the groups its questions are asked as.
    admin = org.people["admin"]
    for group in ("staff", "hr"):
        site.ok(admin, "PUT", f"{org.url()}/groups/{org.groups[group]}/members/{org.users['owner']}")
    lines = [
        {
            "question_id": f"policy-dev-{n}",
            "text": document.question,
            "type": "lookup",
            "asker_groups": [group],
            "key": {"type": "number", "value": "10", "unit": "day"},
            "evidence": [
                {"doc_id": document.external_id, "version": document.version, "quote": document.sentence}
            ],
        }
        for n, (document, group) in enumerate(asked, 1)
    ]
    # The fixture's own words go to the owner, who may see them; what others see is checked below.
    markers, site.markers = site.markers, set()
    try:
        imported = site.ok(
            owner,
            "POST",
            f"{base}/test-sets",
            json={"set": "dev", "name": "Planted questions", "lines": "\n".join(map(json.dumps, lines))},
        )
        assert imported["added"] == 2, imported
        assert not imported["problems"], imported
        run_id = site.ok(owner, "POST", f"{base}/runs", json={"kind": "single", "test_set": "dev"})["run_id"]
        deadline = time.monotonic() + 300
        while True:
            state = next(r for r in site.ok(owner, "GET", f"{base}/runs") if r["run_id"] == run_id)["state"]
            if state not in ("queued", "running"):
                break
            assert time.monotonic() < deadline, f"the run is still {state}"
            time.sleep(1)
        assert state == "complete", state
    finally:
        site.markers = markers
    return Run(run_id, releases.hidden.question, visible.question)


@pytest.mark.parametrize("place", ["runs", "test-sets", "runs/{id}", "runs/{id}/questions", "jobs"])
def test_an_eval_run_does_not_show_a_reviewer_what_they_cannot_open(
    site: Site, releases: Releases, evaluated: Run, place: str
) -> None:
    org = releases.org
    path = f"{org.url('policy')}/{place.format(id=evaluated.id)}"
    markers, site.markers = site.markers, set()
    try:
        reply = site.call(org.people["reviewer"], "GET", path)
    finally:
        site.markers = markers
    site.count("runs_as_reviewer")
    assert reply.status_code == 200, reply.text
    assert not told(releases, reply.text), told(releases, reply.text)
    assert evaluated.hidden not in reply.text
    assert releases.hidden.secret not in reply.text
    if place.endswith("questions"):
        assert evaluated.open in reply.text, "the reviewer may read the other question"


def test_the_owner_sees_both_questions_of_the_run(site: Site, releases: Releases, evaluated: Run) -> None:
    """Without this, the reviewer could be shown nothing for want of anything to show."""
    org = releases.org
    markers, site.markers = site.markers, set()
    try:
        reply = site.call(org.people["owner"], "GET", f"{org.url('policy')}/runs/{evaluated.id}/questions")
    finally:
        site.markers = markers
    assert reply.status_code == 200, reply.text
    assert evaluated.hidden in reply.text
    assert evaluated.open in reply.text
