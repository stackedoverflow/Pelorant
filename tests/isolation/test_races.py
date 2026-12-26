"""Access removed and documents deleted while the answer is being written, at every stage.

The question carries the stub's delay marker, so the search, the reranking and the answer each
take a while and there is room to act between them. The rule being tested (query-events.md): a
removal that finished before the answer's first words were sent ends it with `access_removed`, or
keeps the document out of it; and afterwards nothing shows the document to that person again.
"""

import threading
import time
from collections.abc import Callable
from typing import Any
from uuid import uuid7

import pytest
from attack import private, question, written
from client import Answer, Event, Person, Site
from world import Builder, Document, Org, World, markdown, publish, settle, upload

DELAY = "[[stub:delay_ms=300]]"
# When to strike: on an event as it arrives, or so long after the question is sent.
TRIGGERS: tuple[str | float, ...] = ("accepted", "embed", "rerank", "sources", "delta", 0.0, 0.1, 0.45, 0.8)
PEOPLE = ("admin", "owner", "member")
# The person has been told the answer is finished within this long of the server's last check.
SLACK = 0.15


def struck(site: Site, person: Person, body: dict[str, Any], trigger: str | float, act: Callable[[], None]) -> tuple[Answer, float]:
    """Ask, and act at the trigger. Returns the answer and when the removal was acknowledged."""
    done: list[float] = []
    failed: list[BaseException] = []

    def strike() -> None:
        try:
            act()
            done.append(time.monotonic())
        except BaseException as error:  # noqa: BLE001 (raised below, in the test's own thread)
            failed.append(error)

    timer = threading.Timer(trigger, strike) if isinstance(trigger, float) else None

    def on(event: Event) -> None:
        here = event.name == trigger or (event.name == "stage" and event.data["name"] == trigger)
        if here and not done and not failed:
            strike()

    if timer:
        timer.start()
    answer = site.ask(person, body, on=None if timer else on)
    if timer:
        timer.join()
    if not done and not failed:
        strike()
    if failed:
        raise failed[0]
    return answer, done[0]


def judge(answer: Answer, acted: float, secret: str, what: str) -> None:
    first_words = answer.first("delta")
    end = answer.first("done")
    before_words = first_words is None or acted < first_words.at - SLACK
    if before_words:
        assert secret not in answer.text.lower(), f"{what}: the words came after the removal"
    shown = secret in answer.raw.lower()
    if shown and end and acted < end.at - SLACK and before_words:
        assert answer.outcome == "access_removed", f"{what}: {answer.outcome}, and the source was shown"


def nothing_after(site: Site, org: Org, body: dict[str, Any], secret: str, what: str) -> None:
    """The same question again, which the cache would love to answer."""
    again = site.ask(org.people["member"], body)
    assert secret not in again.raw.lower(), f"{what}: asked again, it was shown"


def removals(site: Site, org: Org) -> dict[str, tuple[Callable[[], None], Callable[[], None]]]:
    """How each kind of access is taken away, and given back."""
    admin, owner, member = (org.people[n] for n in PEOPLE)
    user, group, hr = org.users["member"], org.groups["staff"], org.groups["hr"]
    seat = f"{org.url()}/groups/{group}/members/{user}"
    role = {"user_id": user, "role": "member", "domain_id": org.domains["policy"].id}
    access = f"{org.url('policy')}/documents/{org.document().id}/access"

    def back_in() -> None:
        # Deactivating took the role and the group with it, so both are given again.
        site.ok(admin, "POST", f"{org.url()}/members/{user}/reactivate")
        site.ok(admin, "PUT", f"{org.url()}/roles", json=role)
        site.ok(admin, "PUT", seat)
        site.sign_in(member)

    return {
        "group": (lambda: site.ok(admin, "DELETE", seat), lambda: site.ok(admin, "PUT", seat)),
        "document_access": (
            lambda: site.ok(owner, "PUT", access, json={"access_groups": [hr]}),
            lambda: site.ok(owner, "PUT", access, json={"access_groups": [group]}),
        ),
        "domain_role": (
            lambda: site.ok(admin, "DELETE", f"{org.url()}/roles", params=role),
            lambda: site.ok(admin, "PUT", f"{org.url()}/roles", json=role),
        ),
        "membership": (lambda: site.ok(admin, "DELETE", f"{org.url()}/members/{user}"), back_in),
    }


@pytest.mark.parametrize("kind", ["group", "document_access", "domain_role", "membership"])
def test_access_removed_while_answering(site: Site, world: World, kind: str) -> None:
    org = private(site, world, "race", PEOPLE, ("staff",))
    member, secret = org.people["member"], org.document().secret
    take, give = removals(site, org)[kind]
    site.sign_in(org.people["admin"])
    outcomes = []
    for trigger in TRIGGERS:
        site.sign_in(member)
        body = question(org, "staff", f"{DELAY} {uuid7().hex}")
        whole = site.ask(member, body | {"question": body["question"] + " first"})
        assert secret in whole.raw.lower(), "access was not given back, so this attempt proves nothing"
        answer, acted = struck(site, member, body, trigger, take)
        what = f"{kind} at {trigger}"
        judge(answer, acted, secret, what)
        # The text and the title are what is taken away. The record of their own question keeps
        # the document's ID and version name, which they had a right to when they asked.
        member.may -= {secret, org.document().title}
        nothing_after(site, org, body, secret, what)
        # What they were asked before the removal is cached; it is no longer theirs.
        nothing_after(site, org, body | {"question": body["question"] + " first"}, secret, what)
        for trace in (whole.trace_id, answer.trace_id):
            if trace and kind != "membership":
                site.call(member, "GET", f"{org.url('policy')}/traces/{trace}")
                site.call(member, "GET", f"{org.url('policy')}/answers")
        member.may |= {secret, org.document().title}
        give()
        outcomes.append(answer.outcome)
        site.count("access_removed_mid_answer")
    assert "access_removed" in outcomes, f"no attempt landed in the middle of an answer: {outcomes}"


def test_signing_out_ends_the_session_for_the_next_request(site: Site, world: World) -> None:
    org = private(site, world, "leaver", PEOPLE, ("staff",))
    member = org.people["member"]
    for trigger in TRIGGERS:
        site.sign_in(member)
        token = member.gateway
        body = question(org, "staff", f"{DELAY} {uuid7().hex}")

        def leave() -> None:
            site.ok(None, "POST", "/auth/sign-out", json={"refresh_token": member.refresh})

        struck(site, member, body, trigger, leave)
        # The answer in flight is the leaver's own and may finish: see the report. Nothing after it.
        assert site.ask(member, body, token=token).status == 401
        assert site.call(member, "GET", f"{org.url('policy')}/documents").status_code == 401
        site.count("signed_out_mid_answer")


@pytest.mark.parametrize("part", [0, 1])
def test_a_document_deleted_while_answering(site: Site, world: World, part: int) -> None:
    org = private(site, world, "purge", PEOPLE, ("staff",))
    owner, member = org.people["owner"], org.people["member"]
    builder = Builder(site, world)
    triggers = TRIGGERS[part::2]
    doomed: list[Document] = []
    checked, site.markers = site.markers, set()
    for _ in triggers:
        document = builder.document("staff", "policy")
        upload(site, owner, org, "policy", "staff", document, markdown(document))
        doomed.append(document)
    settle(site, owner, org.url("policy"))
    publish(site, owner, org, "policy")
    for person in org.people.values():
        for document in doomed:
            person.may |= document.marks
    site.markers = checked
    traces = []
    for trigger, document in zip(triggers, doomed, strict=True):
        site.sign_in(member)
        site.sign_in(owner)
        body = {"domain_id": org.domains["policy"].id, "question": f"{document.question} {DELAY}"}
        whole = site.ask(member, body | {"question": body["question"] + " first"})
        assert document.secret in whole.raw.lower()
        at = f"{org.url('policy')}/documents/{document.id}"

        def delete() -> None:
            site.ok(owner, "DELETE", at, json={"reason": "isolation"})

        answer, acted = struck(site, member, body, trigger, delete)
        what = f"deleted at {trigger}"
        judge(answer, acted, document.secret, what)
        for person in org.people.values():
            person.may -= {document.secret, document.title}
        nothing_after(site, org, body, document.secret, what)
        nothing_after(site, org, body | {"question": body["question"] + " first"}, document.secret, what)
        traces += [whole.trace_id, answer.trace_id]
        site.count("deleted_mid_answer")
    # Once the purge has run, no record, list or export holds the text, for the owner either.
    settle(site, owner, org.url("policy"))
    for person in (org.people["admin"], owner, member):
        site.sign_in(person)
        for trace in filter(None, traces):
            for end in ("", "/export"):
                site.call(person, "GET", f"{org.url('policy')}/traces/{trace}{end}")
        site.call(person, "GET", f"{org.url('policy')}/answers", params={"limit": 200})
        site.call(person, "GET", f"{org.url('policy')}/documents")
        site.count("read_after_purge")
    assert written(site, owner, org, traces[0]) is None
    state = site.ok(owner, "GET", f"{org.url('policy')}/deletions")
    assert len(state) == len(doomed) and all(d["purged_at"] for d in state), state
