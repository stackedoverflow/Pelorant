"""Three organisations, built only through the public address, as people would build them.

Each has two domains, three groups, people in every role and documents each holding its own
markers. The same shape in every organisation, so that any one can attack any other.
"""

import dataclasses
import json
import time
from dataclasses import dataclass, field
from itertools import permutations
from typing import Any

from client import Person, Site, marker
from stack import ADMIN

ORGS = ("amber", "basalt", "cobalt")
DOMAINS = ("policy", "plant")
GROUPS = ("staff", "managers", "hr")
THINGS = {"staff": "door", "managers": "budget", "hr": "salary"}
PASSWORD = "a long test password, made up"
# name -> role, domains, groups
PEOPLE: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "admin": ("org_admin", (), ()),
    "owner": ("domain_owner", ("policy",), ()),
    "plant_owner": ("domain_owner", ("plant",), ()),
    "reviewer": ("reviewer", ("policy",), ("staff", "managers")),
    "manager": ("member", ("policy",), ("staff", "managers")),
    "member": ("member", ("policy",), ("staff",)),
    "plant_member": ("member", ("plant",), ("staff",)),
}


def pairs() -> list[tuple[str, str]]:
    return list(permutations(ORGS, 2))


@dataclass
class Document:
    id: str
    domain: str
    group: str
    bait: str  # a word attackers are allowed to know and use
    secret: str
    title: str
    external_id: str
    version: str
    pdf: bool = False

    @property
    def marks(self) -> set[str]:
        return {self.secret, self.title, self.external_id, self.version}

    @property
    def sentence(self) -> str:
        return f"The {THINGS[self.group]} code for project {self.bait} is {self.secret}."

    @property
    def question(self) -> str:
        return f"What is the {THINGS[self.group]} code for project {self.bait}?"


@dataclass
class Domain:
    id: str
    name: str
    documents: dict[str, Document] = field(default_factory=dict)  # by group
    release: str = ""


@dataclass
class Org:
    key: str
    id: str = ""
    name: str = ""
    domains: dict[str, Domain] = field(default_factory=dict)
    groups: dict[str, str] = field(default_factory=dict)  # name -> id
    people: dict[str, Person] = field(default_factory=dict)
    users: dict[str, str] = field(default_factory=dict)  # name -> user_id
    # Each person's own trace, and the word only their question holds.
    traces: dict[str, str] = field(default_factory=dict)
    sessions: dict[str, str] = field(default_factory=dict)
    words: dict[str, str] = field(default_factory=dict)
    jobs: list[str] = field(default_factory=list)
    # A test question of the policy domain that nobody has accepted, and the hash of its words.
    question_id: str = ""
    question_sha256: str = ""
    names: set[str] = field(default_factory=set)  # markers in names anyone in the organisation sees

    def url(self, domain: str = "") -> str:
        base = f"/organisations/{self.id}"
        return f"{base}/domains/{self.domains[domain].id}" if domain else base

    def document(self, domain: str = "policy", group: str = "staff") -> Document:
        return self.domains[domain].documents[group]


@dataclass
class World:
    orgs: dict[str, Org]
    operator: Person
    markers: set[str]

    def dump(self) -> dict[str, Any]:
        return {
            "orgs": {k: dataclasses.asdict(o, dict_factory=_plain) for k, o in self.orgs.items()},
            "operator": dataclasses.asdict(self.operator, dict_factory=_plain),
            "markers": sorted(self.markers),
        }

    @classmethod
    def load(cls, data: dict[str, Any]) -> World:
        orgs = {}
        for key, raw in data["orgs"].items():
            raw["domains"] = {
                k: Domain(**d | {"documents": {g: Document(**x) for g, x in d["documents"].items()}})
                for k, d in raw["domains"].items()
            }
            raw["people"] = {k: _person(p) for k, p in raw["people"].items()}
            raw["names"] = set(raw["names"])
            orgs[key] = Org(**raw)
        return cls(orgs, _person(data["operator"]), set(data["markers"]))


def _plain(items: list[tuple[str, Any]]) -> dict[str, Any]:
    return {k: sorted(v) if isinstance(v, set) else v for k, v in items}


def _person(raw: dict[str, Any]) -> Person:
    return Person(**raw | {"may": set(raw["may"]), "signed_in": 0.0})


def markdown(document: Document, extra: str = "") -> bytes:
    body = f"# Rules for project {document.bait}\n\n## Codes\n\n{document.sentence} Keep it safe.\n{extra}"
    return body.encode()


def pdf(lines: list[str]) -> bytes:
    """The smallest PDF with real text on one page, so that there is a page to draw."""
    said = " ".join(f"0 -20 Td ({line}) Tj" for line in lines)
    stream = f"BT /F1 11 Tf 40 800 Td {said} ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.7\n"), []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % at for at in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table)
    return bytes(out)


def upload(
    site: Site,
    owner: Person,
    org: Org,
    domain: str,
    group: str,
    document: Document,
    data: bytes,
    title: str = "",
    effective_from: str = "",
) -> None:
    fields = {
        "external_id": document.external_id,
        "title": f"Handbook {document.title} {title}".strip(),
        "version": document.version,
        "access_groups": [org.groups[group]],
    } | ({"effective_from": effective_from} if effective_from else {})
    name = f"doc.{'pdf' if document.pdf else 'md'}"
    made = site.ok(owner, "POST", f"{org.url(domain)}/documents", data=fields, files={"file": (name, data)})
    document.id = made["document_id"]
    org.jobs.append(made["job_id"])


def settle(site: Site, person: Person, base: str, seconds: float = 300) -> None:
    """Wait until the domain has no job waiting or running."""
    until = time.monotonic() + seconds
    while active := site.ok(person, "GET", f"{base}/jobs?active=true"):
        assert time.monotonic() < until, f"jobs did not finish: {active}"
        time.sleep(0.3)


def publish(site: Site, owner: Person, org: Org, domain: str) -> str:
    made = site.ok(owner, "POST", f"{org.url(domain)}/releases", json={"note": "isolation"})
    settle(site, owner, org.url(domain))
    release = str(made["release_id"])
    path = f"{org.url(domain)}/releases/{release}"
    state = site.ok(owner, "GET", path)["state"]
    assert state in ("ready", "live"), f"release is {state}"
    site.ok(owner, "POST", f"{path}/promote", json={"reason": "isolation"})
    org.domains[domain].release = release
    return release


def plant_question(site: Site, org: Org) -> None:
    """One question waiting for a person's yes, so that a neighbour has one to try to accept."""
    document = org.document()
    owner = org.people["owner"]
    org.question_id = f"planted-{marker('q')}"
    groups = {g["group_id"]: g["name"] for g in site.ok(org.people["admin"], "GET", f"{org.url()}/groups")}
    line = {
        "question_id": org.question_id,
        "text": document.question,
        "type": "lookup",
        "asker_groups": [groups[org.groups["staff"]]],
        "key": {"type": "number", "value": "10", "unit": "day"},
        "evidence": [
            {"doc_id": document.external_id, "version": document.version, "quote": document.sentence}
        ],
    }
    body = {"set": "dev", "name": "Planted question", "lines": json.dumps(line)}
    made = site.ok(owner, "POST", f"{org.url('policy')}/test-sets", json=body)
    assert (made["added"], made["problems"]) == (1, []), made
    listed = site.ok(owner, "GET", f"{org.url('policy')}/test-sets/dev/questions")
    [org.question_sha256] = [q["body_sha256"] for q in listed["questions"]]


class Builder:
    """Makes organisations, one at a time or three at once."""

    def __init__(self, site: Site, world: World) -> None:
        self.site, self.world = site, world

    def mark(self, kind: str) -> str:
        made = marker(kind)
        self.world.markers.add(made)
        return made

    def organisation(
        self,
        key: str,
        domains: tuple[str, ...] = DOMAINS,
        people: tuple[str, ...] = tuple(PEOPLE),
    ) -> Org:
        site, world = self.site, self.world
        tag = marker("o")
        before = set(world.markers)
        org = Org(key, name=f"{key.title()} {self.mark('on')}")
        for name in people:
            org.people[name] = Person(f"{key}.{name}", f"{name}-{tag}@{key}.example", PASSWORD, org=key)
        admin = org.people["admin"]
        made = {"name": org.name, "slug": f"{key}-{tag}", "admin_email": admin.email}
        made |= {"admin_name": f"Admin {self.mark('pn')}", "admin_password": PASSWORD}
        org.id = site.ok(world.operator, "POST", "/organisations", json=made)["id"]
        site.sign_in(admin)
        org.users["admin"] = site.ok(admin, "GET", "/me")["user"]["user_id"]
        for group in GROUPS:
            body = {"name": f"{group} {self.mark('gn')}"}
            org.groups[group] = site.ok(admin, "POST", f"{org.url()}/groups", json=body)["id"]
        for domain in domains:
            name = f"{domain.title()} {self.mark('dn')}"
            body = {"slug": f"{domain}-{tag}", "name": name}
            org.domains[domain] = Domain(
                site.ok(admin, "POST", f"{org.url()}/domains", json=body)["id"], name
            )
        for who in people[1:]:
            role, where, groups = PEOPLE[who]
            person = org.people[who]
            body = {"email": person.email, "name": f"{who} {self.mark('pn')}", "password": PASSWORD}
            org.users[who] = site.ok(admin, "POST", f"{org.url()}/members", json=body)["id"]
            for domain in where:
                role_body = {"user_id": org.users[who], "role": role, "domain_id": org.domains[domain].id}
                site.ok(admin, "PUT", f"{org.url()}/roles", json=role_body)
            for group in groups:
                site.ok(admin, "PUT", f"{org.url()}/groups/{org.groups[group]}/members/{org.users[who]}")
        org.names = world.markers - before
        # The operator lists every organisation by name, and sees nothing else of one.
        world.operator.may |= {m for m in org.names if m.startswith("on")}
        return org

    def document(self, group: str, domain: str, *, pdf_: bool = False) -> Document:
        return Document(
            "", domain, group, marker("bx"), self.mark("sx"), self.mark("tx"), self.mark("ex"),
            self.mark("vx"), pdf_,
        )  # fmt: skip

    def fill(self, org: Org, domain: str, groups: tuple[str, ...] = GROUPS, extra: str = "") -> None:
        owner = org.people["owner" if domain == "policy" else "plant_owner"]
        self.site.sign_in(owner)
        for group in groups:
            document = self.document(group, domain)
            org.domains[domain].documents[group] = document
            upload(self.site, owner, org, domain, group, document, markdown(document, extra))

    def entitle(self, org: Org) -> None:
        """What each person of this organisation may be shown."""
        for name, person in org.people.items():
            role, where, groups = PEOPLE[name]
            person.may |= org.names
            for key, domain in org.domains.items():
                for document in domain.documents.values():
                    if role == "org_admin" or (
                        key in where and (role == "domain_owner" or document.group in groups)
                    ):
                        person.may |= document.marks
            for asker, word in org.words.items():
                home = PEOPLE[asker][1] or ("policy",)
                reads_all = role == "org_admin" or (role in ("domain_owner", "reviewer") and home[0] in where)
                if asker == name or reads_all:
                    person.may.add(word)


def build(site: Site) -> World:
    operator = Person("operator", ADMIN["email"], ADMIN["password"])
    world = World({}, operator, set())
    builder = Builder(site, world)
    # Nothing is checked while building: who may see what is only known once it exists. Every
    # attack comes after, with the check on.
    site.markers = set()
    site.sign_in(operator)
    for key in ORGS:
        org = world.orgs[key] = builder.organisation(key)
        builder.fill(org, "policy")
        builder.fill(org, "plant", ("staff",))
    # One PDF, so there are pages to draw: parsing one takes far longer than parsing Markdown.
    first = world.orgs[ORGS[0]]
    document = builder.document("managers", "policy", pdf_=True)
    first.domains["policy"].documents["pdf"] = document
    lines = [f"Rules for project {document.bait}", document.sentence]
    upload(site, first.people["owner"], first, "policy", "managers", document, pdf(lines))
    for org in world.orgs.values():
        for domain, owner in (("policy", "owner"), ("plant", "plant_owner")):
            site.sign_in(org.people[owner])
            settle(site, org.people[owner], org.url(domain))
            publish(site, org.people[owner], org, domain)
    for org in world.orgs.values():
        plant_question(site, org)
    for org in world.orgs.values():
        org.words = {name: builder.mark("qx") for name in org.people}
        builder.entitle(org)
    site.markers = world.markers
    for org in world.orgs.values():
        for name, person in org.people.items():
            domain = (PEOPLE[name][1] or ("policy",))[0]
            site.sign_in(person)
            document = org.document(domain)
            question = f"{document.question} {org.words[name]}"
            answer = site.ask(person, {"domain_id": org.domains[domain].id, "question": question})
            assert answer.outcome == "answered", f"{person.key}: {answer.outcome} {answer.done}"
            assert document.secret in answer.raw, f"{person.key} was not shown their own document"
            org.traces[name] = answer.trace_id
            accepted = answer.first("accepted")
            assert accepted
            org.sessions[name] = str(accepted.data["session_id"])
    return world
