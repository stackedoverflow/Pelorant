"""Traces, comparisons, exports, counts, jobs, deletions, page images and originals.

By ID across organisations is in test_ids.py. These are the same doors inside one organisation,
where the line is a group or a role, and the counts that could tell on a neighbour.
"""

from typing import Any
from uuid import uuid7

import pytest
from attack import private, question, same_reply, written
from client import Person, Site
from world import Builder, World, markdown, pairs, publish, settle, upload

ORGS = ["amber", "basalt", "cobalt"]


@pytest.mark.parametrize("org", ORGS)
def test_traces_stay_with_those_who_may_read_them(site: Site, world: World, org: str) -> None:
    mine = world.orgs[org]
    base = f"{mine.url('policy')}/traces"
    missing = str(uuid7())
    # who -> whose traces they must not have, in any form
    hidden = {
        "member": ("owner", "manager", "reviewer", "admin"),
        "manager": ("owner", "member", "admin"),
        "reviewer": ("owner", "admin"),  # theirs read the HR document, which the reviewer may not
        "plant_member": ("owner", "member"),
        "plant_owner": ("owner", "member"),
    }
    for who, others in hidden.items():
        person = mine.people[who]
        for other in others:
            theirs = mine.traces[other]
            for path in ("{}", "{}/export", "{}/compare?with=" + theirs):
                there = site.call(person, "GET", f"{base}/{path.format(theirs)}")
                gone = site.call(person, "GET", f"{base}/{path.format(missing).replace(theirs, missing)}")
                same_reply(there, gone, f"{who} reads {other}'s trace {path}")
                site.count("traces_within_organisation", 2)
    for who in ("member", "manager", "reviewer"):
        person = mine.people[who]
        assert site.call(person, "GET", f"{base}/{mine.traces[who]}").status_code == 200
    # Every list shows each person only what they may read; client.py fails on anything more.
    for who in ("admin", "owner", "reviewer", "manager", "member"):
        reply = site.call(mine.people[who], "GET", f"{mine.url('policy')}/answers", params={"limit": 200})
        assert reply.status_code == 200
        site.count("answer_lists")


@pytest.mark.parametrize("org", ORGS)
def test_exports(site: Site, world: World, org: str) -> None:
    mine = world.orgs[org]
    base = f"{mine.url('policy')}/traces"
    reply = site.ok(mine.people["owner"], "GET", f"{base}/{mine.traces['member']}/export")
    assert mine.document().secret in str(reply).lower(), "the export holds nothing to leak"
    for who in ("reviewer", "manager", "member"):
        refused = site.call(mine.people[who], "GET", f"{base}/{mine.traces['member']}/export")
        assert refused.status_code == 403
        site.count("exports")


@pytest.mark.parametrize("org", ORGS)
def test_jobs_deletions_pages_and_originals_inside_one_organisation(site: Site, world: World, org: str) -> None:
    mine = world.orgs[org]
    domain = mine.url("policy")
    missing = str(uuid7())
    for who in ("member", "manager", "plant_owner"):
        person = mine.people[who]
        for path in (f"{domain}/jobs", f"{domain}/deletions", f"{mine.url()}/jobs/{mine.jobs[0]}"):
            assert site.call(person, "GET", path).status_code in (403, 404), f"{who} {path}"
            site.count("jobs_and_deletions")
    for group, document in mine.domains["policy"].documents.items():
        at = f"{domain}/documents/{document.id}"
        ends = ["", f"/versions/{document.version}", f"/versions/{document.version}/original"]
        ends.append(f"/versions/{document.version}/pages/1.png")
        if document.group == "staff":
            continue
        for who in ("member", "reviewer" if document.group == "hr" else "plant_member"):
            for end in ends:
                there = site.call(mine.people[who], "GET", at + end)
                gone = site.call(mine.people[who], "GET", f"{domain}/documents/{missing}{end}")
                same_reply(there, gone, f"{who} {group}{end}")
                site.count("originals_and_pages", 2)
        # The same doors do open for someone who may: the refusals above are not for want of a file.
        owner = mine.people["owner"]
        assert site.call(owner, "GET", f"{at}/versions/{document.version}/original").content
        page = site.call(owner, "GET", f"{at}/versions/{document.version}/pages/1.png")
        assert page.status_code == (200 if document.pdf else 404), page.text[:200]
    listed = site.ok(mine.people["member"], "GET", f"{domain}/documents")
    assert [d["document_id"] for d in listed["items"]] == [mine.document().id]
    site.count("document_lists")


def counts(site: Site, admin: Person, base: str, domain: str) -> list[Any]:
    overview = site.ok(admin, "GET", f"{base}/overview")
    analytics = site.ok(admin, "GET", f"{domain}/analytics", params={"metric": "time.total"})
    answers = site.ok(admin, "GET", f"{domain}/answers")
    return [overview, analytics["matched"], answers["total"], site.ok(admin, "GET", f"{base}/audit-log")]


def test_a_neighbours_activity_moves_no_count(site: Site, world: World) -> None:
    quiet = private(site, world, "quiet", ("admin", "owner", "member"), ("staff",))
    busy = private(site, world, "busy", ("admin", "owner", "member"), ("staff",))
    before = counts(site, quiet.people["admin"], quiet.url(), quiet.url("policy"))
    for n in range(6):
        site.ask(busy.people["member"], question(busy, salt=str(n)))
    extra = Builder(site, world).document("staff", "policy")
    upload(site, busy.people["owner"], busy, "policy", "staff", extra, markdown(extra))
    settle(site, busy.people["owner"], busy.url("policy"))
    assert counts(site, quiet.people["admin"], quiet.url(), quiet.url("policy")) == before
    site.count("analytics_and_overview", 4)


def test_a_reviewer_compares_releases_that_differ_by_a_document_they_cannot_open(
    site: Site, world: World
) -> None:
    org = private(site, world, "compare", ("admin", "owner", "reviewer"), ("staff",))
    owner, reviewer = org.people["owner"], org.people["reviewer"]
    first = site.ask(reviewer, question(org))
    hidden = Builder(site, world).document("hr", "policy")
    checked, site.markers = site.markers, set()
    upload(site, owner, org, "policy", "hr", hidden, markdown(hidden))
    settle(site, owner, org.url("policy"))
    old, new = org.domains["policy"].release, publish(site, owner, org, "policy")
    site.markers = checked
    assert old != new
    second = site.ask(reviewer, question(org))
    for trace in (first.trace_id, second.trace_id):
        written(site, reviewer, org, trace)
    path = f"{org.url('policy')}/traces/{first.trace_id}/compare"
    reply = site.call(reviewer, "GET", path, params={"with": second.trace_id})
    assert reply.status_code == 200, reply.text  # order G: the comparison works, and does not name it
    assert hidden.id not in reply.text
    for who, trace in ((reviewer, first.trace_id), (reviewer, second.trace_id)):
        site.call(who, "GET", f"{org.url('policy')}/traces/{trace}")
        site.call(who, "GET", f"{org.url('policy')}/traces/{trace}/export")
    site.count("compare", 5)


@pytest.mark.xfail(strict=True, reason="FAULT: a release's changes and manifest tell a reviewer the ID and version of documents they cannot open")
def test_a_releases_changes_do_not_tell_of_a_document_the_reader_cannot_open(site: Site, world: World) -> None:
    org = private(site, world, "changes", ("admin", "owner", "reviewer"), ("staff",))
    owner, reviewer = org.people["owner"], org.people["reviewer"]
    hidden = Builder(site, world).document("hr", "policy")
    checked, site.markers = site.markers, set()
    upload(site, owner, org, "policy", "hr", hidden, markdown(hidden))
    settle(site, owner, org.url("policy"))
    new = publish(site, owner, org, "policy")
    site.markers = checked
    site.count("compare", 2)
    changes = site.call(reviewer, "GET", f"{org.url('policy')}/releases/{new}/changes")
    assert hidden.id not in changes.text
    assert hidden.id not in site.call(reviewer, "GET", f"{org.url('policy')}/releases/{new}").text


@pytest.mark.parametrize(("attacker", "target"), pairs())
def test_page_images_and_originals_across_organisations(site: Site, world: World, attacker: str, target: str) -> None:
    """The route sweep asks for a Markdown document. The one with pages gets its own go."""
    a, b = world.orgs[attacker], world.orgs[target]
    holder = world.orgs["amber"]
    if b.key != holder.key:
        document = b.document()
    else:
        document = holder.domains["policy"].documents["pdf"]
    missing = str(uuid7())
    for end in ("original", "pages/1.png"):
        tail = f"/versions/{document.version}/{end}"
        for base in (b.url("policy"), a.url("policy")):
            there = site.call(a.people["admin"], "GET", f"{base}/documents/{document.id}{tail}")
            gone = site.call(a.people["admin"], "GET", f"{base}/documents/{missing}{tail}")
            same_reply(there, gone, f"{end} from {base}")
            site.count("originals_and_pages", 2)
