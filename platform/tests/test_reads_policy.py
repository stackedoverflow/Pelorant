"""Migration 0003 rewrote who may read a trace, to look access up once per query and not once per row.
It must let exactly the same people see exactly the same traces as the policy it replaced.

Each person's view is read twice in a transaction that is rolled back: with the policy the
migrations made, and with the old text put back. Row security is applied as `pelorant_app`.
"""

from dataclasses import dataclass
from itertools import product
from uuid import UUID, uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.support import Tenant, User, World

# contracts/schema.sql before migration 0003 (commit 27af25d), word for word.
OLD_POLICY = """
CREATE POLICY readable ON traces USING (org_id = pelorant_org() AND (SELECT pelorant_may_read_content()) AND ((SELECT pelorant_system())
  OR EXISTS (SELECT 1 FROM pelorant_access() a WHERE a.domain_id = traces.domain_id AND (a.every_group OR (
       (traces.user_id = pelorant_user() OR pelorant_reviews(traces.domain_id))
       AND NOT EXISTS (SELECT 1 FROM unnest(traces.documents) x WHERE NOT EXISTS (SELECT 1 FROM documents d WHERE d.org_id = traces.org_id AND d.document_id = x)))))))
"""


@dataclass(frozen=True)
class Person:
    name: str
    org_id: UUID | None
    user_id: UUID | None
    system: bool = False
    groups: str = ""


@dataclass
class Trace:
    org_id: UUID
    domain: UUID
    user_id: UUID | None
    documents: str


@dataclass
class Site:
    people: dict[str, Person]
    traces: dict[UUID, Trace]


DOCUMENTS = ("none", "staff", "managers", "both", "deleted", "gone", "staff+deleted")


async def _organisation(world: World, label: str, site: Site) -> tuple[Tenant, dict[str, User]]:
    tenant = await world.tenant()
    org = tenant.org_id
    people = dict(tenant.users)
    for name, role, domain in (
        ("manager", "member", tenant.domain),
        ("nobody", "member", tenant.domain),  # in no group
        ("outsider", None, None),  # in the organisation with no role
        ("second_reviewer", "reviewer", tenant.other_domain),
        ("second_member", "member", tenant.other_domain),
        ("second_owner", "domain_owner", tenant.other_domain),
        ("left", "org_admin", None),  # deactivated below
    ):
        people[name] = await world.user(org)
        if role:
            await world.role(people[name], role, domain)
    # Someone with two roles in two domains.
    people["both_domains"] = await world.user(org)
    await world.role(people["both_domains"], "member", tenant.domain)
    await world.role(people["both_domains"], "reviewer", tenant.other_domain)
    await world.sql("UPDATE users SET active = false WHERE user_id = :u", u=people["left"].user_id)

    groups = {"staff": uuid7(), "managers": uuid7()}
    members = {
        "staff": [n for n in people if n not in ("nobody", "outsider")],
        "managers": ["manager", "second_reviewer"],
    }
    for name, group in groups.items():
        await world.sql(
            "INSERT INTO groups (org_id, group_id, name) VALUES (:o, :g, :n)", o=org, g=group, n=name
        )
        for person in members[name]:
            await world.sql(
                "INSERT INTO group_members (org_id, group_id, user_id) VALUES (:o, :g, :u)",
                o=org, g=group, u=people[person].user_id,
            )  # fmt: skip

    for domain in (tenant.domain, tenant.other_domain):
        held: dict[str, UUID] = {"gone": uuid7()}  # a document ID with no row at all
        for kind, readers, deleted in (
            ("staff", "staff", False),
            ("managers", "managers", False),
            ("deleted", "staff", True),
        ):
            held[kind] = uuid7()
            await world.sql(
                "INSERT INTO documents (org_id, document_id, domain_id, external_id, title, family, access_groups, deleted_at) "
                "VALUES (:o, :doc, :d, :x, 'T', 'F', :g, CASE WHEN :gone THEN now() END)",
                o=org, doc=held[kind], d=domain, x=f"{kind}-{held[kind]}", g=[groups[readers]], gone=deleted,
            )  # fmt: skip
        used = {
            "none": [], "staff": [held["staff"]], "managers": [held["managers"]],
            "both": [held["staff"], held["managers"]], "deleted": [held["deleted"]], "gone": [held["gone"]],
            "staff+deleted": [held["staff"], held["deleted"]],
        }  # fmt: skip
        askers: list[User | None] = [
            people[n] for n in ("member", "manager", "reviewer", "nobody", "second_member")
        ]
        askers.append(None)  # an eval run's answer has no asker
        for asker, documents in product(askers, DOCUMENTS):
            trace_id = uuid7()
            user_id = None if asker is None else asker.user_id
            await world.sql(
                "INSERT INTO traces (org_id, trace_id, domain_id, user_id, kind, traffic, role, release_id, started_at, "
                "outcome, complete, degraded, total_us, cost_nano, documents, record) VALUES (:o, :t, :d, :u, 'live', "
                "'simulated', 'live', 'r', now(), 'answered', true, false, 1, 0, :docs, '{}')",
                o=org, t=trace_id, d=domain, u=user_id, docs=used[documents],
            )  # fmt: skip
            site.traces[trace_id] = Trace(org, domain, user_id, documents)

    for name, user in people.items():
        site.people[f"{label}.{name}"] = Person(f"{label}.{name}", org, user.user_id)
    site.people[f"{label}.eval_run"] = Person(f"{label}.eval_run", org, None, system=True)
    for group_name, group in groups.items():
        key = f"{label}.eval_as_{group_name}"
        site.people[key] = Person(key, org, None, system=True, groups=str(group))
    site.people[f"{label}.no_user"] = Person(f"{label}.no_user", org, None)
    return tenant, people


@pytest.fixture
async def site(world: World) -> Site:
    made = Site({}, {})
    first, first_people = await _organisation(world, "a", made)
    second, second_people = await _organisation(world, "b", made)
    granted, ungranted = await world.user(None), await world.user(None)
    await world.grant(first, granted)
    for label, admin in (("granted", granted), ("ungranted", ungranted)):
        for org_name, org in (("a", first), ("b", second)):
            key = f"{label}_admin_in_{org_name}"
            made.people[key] = Person(key, org.org_id, admin.user_id)
    # Claiming an organisation one doesn't belong to.
    for name in ("org_admin", "reviewer", "member"):
        key = f"a.{name}_claiming_b"
        made.people[key] = Person(key, second.org_id, first_people[name].user_id)
    made.people["no_organisation"] = Person("no_organisation", None, second_people["org_admin"].user_id)
    return made


async def _seen(owner: AsyncEngine, person: Person, old: bool) -> set[UUID]:
    async with owner.connect() as conn:
        changes = await conn.begin()
        try:
            if old:
                await conn.execute(text("DROP POLICY readable ON traces"))
                await conn.execute(text(OLD_POLICY))
            await conn.execute(text("SET LOCAL ROLE pelorant_app"))
            for name, value in (
                ("pelorant.org", person.org_id),
                ("pelorant.user", person.user_id),
                ("pelorant.system", "on" if person.system else ""),
                ("pelorant.groups", person.groups),
            ):
                await conn.execute(
                    text("SELECT set_config(:n, :v, true)"), {"n": name, "v": str(value or "")}
                )
            return set((await conn.execute(text("SELECT trace_id FROM traces"))).scalars())
        finally:
            await changes.rollback()


async def test_the_new_trace_policy_shows_each_person_what_the_old_one_did(
    site: Site, owner: AsyncEngine
) -> None:
    seen = {}
    for name, person in site.people.items():
        new, old = await _seen(owner, person, old=False), await _seen(owner, person, old=True)
        # Everyone here belongs to this site, so nothing another test stored is theirs to see.
        assert new == old, (name, [site.traces[t] for t in new ^ old][:5])
        assert new <= site.traces.keys(), name
        seen[name] = new

    # The comparison means something only if people really see different things.
    org = site.people["a.org_admin"].org_id
    domains = {t.domain for t in site.traces.values() if t.org_id == org}
    everything = {i for i, t in site.traces.items() if t.org_id == org}
    assert len(domains) == 2
    assert seen["a.org_admin"] == seen["a.eval_run"] == seen["granted_admin_in_a"] == everything
    assert 0 < len(seen["a.domain_owner"]) == len(everything) // 2
    for nobody in ("a.outsider", "a.left", "a.no_user", "ungranted_admin_in_a", "granted_admin_in_b",
                   "a.org_admin_claiming_b", "a.reviewer_claiming_b", "a.member_claiming_b", "no_organisation"):  # fmt: skip
        assert seen[nobody] == set(), nobody

    def kinds(name: str) -> tuple[set[str], int, int]:
        rows = [site.traces[i] for i in seen[name]]
        me = site.people[name].user_id
        return {t.documents for t in rows}, len({t.domain for t in rows}), sum(t.user_id != me for t in rows)

    assert kinds("a.member") == ({"none", "staff"}, 1, 0)
    assert kinds("a.manager") == ({"none", "staff", "managers", "both"}, 1, 0)
    assert kinds("a.nobody") == ({"none"}, 1, 0)
    assert kinds("a.reviewer")[:2] == ({"none", "staff"}, 1)
    assert kinds("a.reviewer")[2] > 0
    assert kinds("a.second_reviewer")[:2] == ({"none", "staff", "managers", "both"}, 1)
    # Eval runs read every trace of their organisation, whatever groups they answer as.
    assert seen["a.eval_as_staff"] == seen["a.eval_as_managers"] == everything
