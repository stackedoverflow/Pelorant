"""For every ordered pair of tenants, nothing is read or written across the line.

The table list comes from the database, so a new table fails these tests until it
has forced row security, a policy and a seeded row. Sessions run as `pelorant_app`;
the owner only seeds and supplies rows to try to copy.
"""

# ruff: noqa: S608  table names come from the database catalog, never from input

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from pelorant_platform.core.db import Database
from pelorant_platform.core.scope import SystemScope, _issue
from pelorant_platform.core.settings import REPO_ROOT
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.support import Tenant, User, World

DENIED = "42501"
# Platform defaults: any signed-in person or job reads them (schema.sql policies).
PLATFORM_ROWS_VISIBLE = {"config_values"}

SEED = [
    "INSERT INTO auth_sessions (org_id, auth_session_id, user_id, family_id, family_started_at, token_sha256, expires_at) VALUES (:o, :x, :u, :x, now(), :sha, now() + interval '1 day')",
    "INSERT INTO groups (org_id, group_id, name) VALUES (:o, :g, :sha)",
    "INSERT INTO group_members (org_id, group_id, user_id) VALUES (:o, :g, :u)",
    "INSERT INTO audit_log (org_id, entry_id, action, object_kind, object_id) VALUES (:o, :x, 'seed', 'org', 'x')",
    "INSERT INTO config_values (org_id, domain_id, key, value) VALUES (:o, :d, 'retrieval.fusion_k', '10')",
    "INSERT INTO documents (org_id, document_id, domain_id, external_id, title, family, access_groups) VALUES (:o, :doc, :d, :sha, 'Title', 'f', ARRAY[CAST(:g AS uuid)])",
    "INSERT INTO document_versions (org_id, document_id, version, content_sha256, media_type, bytes, effective_from) VALUES (:o, :doc, '1', :sha, 'text/plain', 1, :day)",
    "INSERT INTO parsed_versions (org_id, document_id, version, parser, text_ref, pages, words) VALUES (:o, :doc, '1', 'p', 'r', 1, 1)",
    "INSERT INTO chunks (org_id, chunk_id, domain_id, document_id, version, parser, chunker, ordinal, text, spans, tokens, content_sha256) VALUES (:o, :sha, :d, :doc, '1', 'p', 'c', 0, 'body', '[]', 1, :sha)",
    "INSERT INTO tombstones (org_id, tombstone_id, domain_id, document_id, reason) VALUES (:o, :x, :d, :doc, 'r')",
    "INSERT INTO embeddings (org_id, domain_id, model, input_sha256, vector, tokens) VALUES (:o, :d, 'm', 'h', '\\x00', 1)",
    "INSERT INTO indexes (org_id, domain_id, index_id, collection, state) VALUES (:o, :d, 'i', 'c', 'ready')",
    "INSERT INTO releases (org_id, domain_id, release_id, config_id, index_id, number, manifest) VALUES (:o, :d, 'r', 'c', 'i', 1, '{}')",
    "INSERT INTO prompts (org_id, prompt_id, sha256, body) VALUES (:o, 'p', :sha, 'b')",
    "INSERT INTO domain_traffic (org_id, domain_id, live_release) VALUES (:o, :d, 'r')",
    "INSERT INTO traffic_history (org_id, domain_id, change_id, change, before, after) VALUES (:o, :d, :x, 'promote', '{}', '{}')",
    "INSERT INTO sessions (org_id, session_id, domain_id, user_id, release_id, role) VALUES (:o, :x, :d, :u, 'r', 'live')",
    "INSERT INTO traces (org_id, trace_id, domain_id, user_id, kind, traffic, role, release_id, started_at, outcome, complete, degraded, total_us, cost_nano, documents, record) VALUES (:o, :trace, :d, :u, 'live', 'user', 'live', 'r', now(), 'answered', true, false, 1, 0, ARRAY[CAST(:doc AS uuid)], '{}')",
    "INSERT INTO test_questions (org_id, domain_id, question_id, set_name, unit_id, body, origin) VALUES (:o, :d, 'q', 'dev', 'u', '{}', 'hand')",
    "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, test_set, test_set_version, record) VALUES (:o, :run, :d, 'compare', 'done', 'dev', '1', '{}')",
    "INSERT INTO sealed_looks (org_id, look_id, domain_id, run_id, test_set_version) VALUES (:o, :x, :d, :run, '1')",
    "INSERT INTO question_results (org_id, run_id, question_id, release_role, unit_id, unit_order, scores, groups) VALUES (:o, :run, 'q', 'live', 'u', 1, '{}', '{}')",
    "INSERT INTO gate_decisions (org_id, decision_id, run_id, look, decision, record) VALUES (:o, :x, :run, 1, 'inconclusive', '{}')",
    "INSERT INTO diagnoses (org_id, diagnosis_id, trace_id, state, record) VALUES (:o, :x, :trace, 'done', '{}')",
    "INSERT INTO human_labels (org_id, label_id, trace_id, metric, verdict, labeller, sampling, probability_bp) VALUES (:o, :x, :trace, 'm', 'yes', :u, 'random', 1)",
    "INSERT INTO judge_verdicts (org_id, trace_id, metric, judge_version, verdict) VALUES (:o, :trace, 'm', '1', '{}')",
    "INSERT INTO jobs (job_id, org_id, kind, payload) VALUES (:x, :o, 'seeded', '{}')",
]


@dataclass
class Seeded:
    tenant: Tenant
    platform_admin: User  # holds a grant on this tenant only


async def seed(world: World) -> Seeded:
    tenant = await world.tenant()
    admin = await world.user(None)
    await world.grant(tenant, admin)
    ids = {
        "o": tenant.org_id,
        "d": tenant.domain,
        "u": tenant.users["member"].user_id,
        "g": uuid7(),
        "doc": uuid7(),
        "run": uuid7(),
        "trace": uuid7(),
        "sha": uuid7().hex,
        "day": date(2026, 1, 1),
    }
    for statement in SEED:
        await world.sql(statement, **ids, x=uuid7())
    return Seeded(tenant, admin)


async def platform_rows(world: World) -> None:
    await world.sql(
        "INSERT INTO config_values (key, value) VALUES ('retrieval.fusion_k', '60') ON CONFLICT DO NOTHING"
    )
    await world.sql(
        "INSERT INTO jobs (job_id, kind, payload) VALUES (:x, 'platform-seeded', '{}')", x=uuid7()
    )
    await world.sql(
        "INSERT INTO audit_log (entry_id, action, object_kind, object_id) VALUES (:x, 'seed', 'platform', 'x')",
        x=uuid7(),
    )


async def tables(world: World) -> list[str]:
    rows = await world.sql(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') ORDER BY 1"
    )
    # A table of no organisation is listed with its reason, and the service role can't touch it at all.
    return [r[0] for r in rows if f"public.{r[0]}" not in global_tables()]


def global_tables() -> dict[str, str]:
    lines = (REPO_ROOT / "platform" / "migrations" / "global_tables.txt").read_text().splitlines()
    return dict(line.split(maxsplit=1) for line in lines if line and not line.startswith("#"))


async def test_every_table_forces_row_security_and_has_a_policy(world: World) -> None:
    rows = await world.sql(
        "SELECT n.nspname || '.' || c.relname AS name, c.relkind::text AS kind, c.relrowsecurity AS rls, "
        "c.relforcerowsecurity AS forced, pg_get_userbyid(c.relowner) AS owner, "
        "has_table_privilege('pelorant_app', c.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE') AS reachable, "
        "EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid AND p.polpermissive) AS policy, "
        "EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attname = 'org_id') AS has_org "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema' AND c.relkind IN ('r','p','v','m','f')"
    )
    listed = global_tables()
    for row in rows:
        assert row.owner != "pelorant_app", row.name
        if row.name in listed:
            assert not row.reachable, row.name
            continue
        assert row.kind in ("r", "p"), f"{row.name}: views and foreign tables can skip row security"
        assert row.rls, f"{row.name} has no row security"
        assert row.forced, f"{row.name} doesn't force row security"
        assert row.policy, f"{row.name} has no policy"
        assert row.has_org, f"{row.name} has no org_id"
    assert set(listed) <= {r.name for r in rows}, "global_tables.txt lists a table that doesn't exist"


async def test_the_service_role_cannot_bypass_row_security(world: World) -> None:
    (role,) = await world.sql(
        "SELECT rolsuper, rolbypassrls, rolinherit, (SELECT count(*) FROM pg_auth_members m WHERE m.member = r.oid) AS memberships "
        "FROM pg_roles r WHERE rolname = 'pelorant_app'"
    )
    assert tuple(role) == (False, False, False, 0)


@dataclass
class Attempt:
    rows: int
    state: str | None  # SQLSTATE when refused


async def attempt(conn: AsyncConnection, statement: str, **values: object) -> Attempt:
    """Run one write and roll it back, whatever happens."""
    savepoint = await conn.begin_nested()
    try:
        result = await conn.execute(text(statement), values)
        return Attempt(result.rowcount, None)
    except DBAPIError as error:
        return Attempt(0, getattr(error.orig, "sqlstate", "unknown"))
    finally:
        await savepoint.rollback()


def refused(result: Attempt) -> bool:
    """Nothing was touched: no row matched, or permission was denied. Any other error proves nothing."""
    return (result.state is None and result.rows == 0) or result.state == DENIED


@asynccontextmanager
async def as_actor(db: Database, seeded: Seeded, actor: str) -> AsyncIterator[AsyncConnection]:
    org = seeded.tenant.org_id
    if actor == "job":
        async with db.system_session(SystemScope(org)) as conn:
            yield conn
        return
    user = seeded.platform_admin if actor == "granted_admin" else seeded.tenant.users[actor]
    async with db.session(_issue(user.user_id, org)) as conn:
        yield conn


ACTORS = ["org_admin", "domain_owner", "reviewer", "member", "granted_admin", "job"]


@pytest.mark.parametrize("actor", ACTORS)
async def test_no_read_or_write_crosses_tenants(db: Database, world: World, actor: str) -> None:
    await platform_rows(world)
    seeded = [await seed(world) for _ in range(3)]
    names = await tables(world)
    victim_rows: dict[tuple[str, UUID], dict[str, Any]] = {}
    for name in names:
        for one in seeded:
            found = await world.sql(
                f"SELECT to_jsonb(t) FROM {name} t WHERE org_id = :o LIMIT 1", o=one.tenant.org_id
            )
            assert found, f"{name} has no seeded row: add one to SEED so it is attacked too"
            victim_rows[name, one.tenant.org_id] = found[0][0]

    for mine in seeded:
        for theirs in seeded:
            if mine is theirs:
                continue
            a, b = mine.tenant.org_id, theirs.tenant.org_id
            async with as_actor(db, mine, actor) as conn:
                for name in names:
                    await _attack(conn, actor, name, a, b, victim_rows[name, b])


async def _attack(
    conn: AsyncConnection, actor: str, name: str, a: UUID, b: UUID, victim: dict[str, Any]
) -> None:
    where = f"{actor}, {name}"
    # Job workers claim jobs of every organisation; that is what pelorant.system is for.
    if actor == "job" and name == "jobs":
        return
    seen = {r[0] for r in await conn.execute(text(f"SELECT org_id FROM {name}"))}
    allowed: set[UUID | None] = {a}
    if name in PLATFORM_ROWS_VISIBLE:
        allowed.add(None)
    if actor == "granted_admin" and name in ("users", "audit_log"):
        allowed.add(None)  # their own account, and the platform's own entries
    if actor == "granted_admin" and name == "orgs":
        allowed |= seen  # platform admins manage every organisation
    assert seen <= allowed, f"{where}: read another tenant's rows"

    columns = [
        r[0]
        for r in await conn.execute(
            text(
                "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:t AS regclass) AND attnum > 0 "
                "AND NOT attisdropped ORDER BY attname <> 'org_id', attnum"
            ),
            {"t": name},
        )
    ]
    writable = [
        c
        for c in columns
        if (
            await conn.execute(text("SELECT has_column_privilege(:t, :c, 'UPDATE')"), {"t": name, "c": c})
        ).scalar()
    ]
    touch = writable[0] if writable else "org_id"

    assert refused(await attempt(conn, f"UPDATE {name} SET {touch} = {touch} WHERE org_id = :b", b=b)), where
    assert refused(await attempt(conn, f"DELETE FROM {name} WHERE org_id = :b", b=b)), where
    assert refused(await attempt(conn, f"UPDATE {name} SET {touch} = {touch} WHERE org_id IS NULL")) or (
        # Their own account, and the platform defaults that only they may change.
        actor == "granted_admin" and name in ("users", "config_values")
    ), f"{where}: changed a platform row"

    # Only columns the role may write, so a refusal comes from row security and not the column list.
    insertable = [
        c
        for c in columns
        if (
            await conn.execute(text("SELECT has_column_privilege(:t, :c, 'INSERT')"), {"t": name, "c": c})
        ).scalar()
    ]
    listed = ", ".join(insertable)
    copied = await attempt(
        conn,
        f"INSERT INTO {name} ({listed}) SELECT {listed} FROM jsonb_populate_record(CAST(NULL AS {name}), CAST(:row AS jsonb))",
        row=json.dumps(victim),
    )
    assert copied.state == DENIED, f"{where}: inserting another tenant's row gave {copied}"

    # Moving one's own row into the other tenant.
    move = await attempt(conn, f"UPDATE {name} SET org_id = :b WHERE org_id = :a", a=a, b=b)
    assert refused(move), f"{where}: moved a row to another tenant: {move}"


async def test_each_tenant_still_reads_its_own_rows(db: Database, world: World) -> None:
    """Without this, a table that denied everything would pass the tests above."""
    seeded = await seed(world)
    async with as_actor(db, seeded, "job") as conn:
        for name in await tables(world):
            count = (
                await conn.execute(
                    text(f"SELECT count(*) FROM {name} WHERE org_id = :o"), {"o": seeded.tenant.org_id}
                )
            ).scalar_one()
            # auth_sessions belong to a person, and a job acts as nobody.
            assert count > 0 or name == "auth_sessions", name
    async with as_actor(db, seeded, "member") as conn:
        for name in ("auth_sessions", "documents", "chunks", "traces", "sessions"):
            assert (await conn.execute(text(f"SELECT count(*) FROM {name}"))).scalar_one() >= 0
        assert (await conn.execute(text("SELECT count(*) FROM auth_sessions"))).scalar_one() == 1
    async with as_actor(db, seeded, "org_admin") as conn:
        for name in await tables(world):
            if name == "auth_sessions":
                continue
            count = (await conn.execute(text(f"SELECT count(*) FROM {name}"))).scalar_one()
            assert count > 0, f"the organisation admin can't read {name}"


async def test_a_missing_scope_returns_no_rows_and_accepts_no_writes(db: Database, world: World) -> None:
    await platform_rows(world)
    seeded = await seed(world)
    names = await tables(world)
    async with db._engine.begin() as conn:
        for name in names:
            seen = {r[0] for r in await conn.execute(text(f"SELECT org_id FROM {name}"))}
            assert seen == set(), name
            assert refused(
                await attempt(conn, f"DELETE FROM {name} WHERE org_id = :o", o=seeded.tenant.org_id)
            )


async def test_members_cannot_write_access_or_content_even_in_their_own_organisation(
    db: Database, world: World
) -> None:
    """The database refuses again, so a missed check in a service isn't a takeover."""
    seeded = await seed(world)
    org, member = seeded.tenant.org_id, seeded.tenant.users["member"].user_id
    async with as_actor(db, seeded, "member") as conn:
        for statement in (
            "INSERT INTO role_assignments (org_id, user_id, role) VALUES (:o, :u, 'org_admin')",
            "INSERT INTO groups (org_id, group_id, name) VALUES (:o, :u, 'mine')",
            "UPDATE users SET active = false WHERE org_id = :o",
            "DELETE FROM documents WHERE org_id = :o",
            "UPDATE domain_traffic SET shadow_bp = 1 WHERE org_id = :o",
            "INSERT INTO domains (org_id, domain_id, slug, name) VALUES (:o, :u, 's', 'n')",
            "INSERT INTO jobs (job_id, org_id, kind, payload) VALUES (:u, :o, 'k', '{}')",
            "UPDATE jobs SET state = 'cancelled' WHERE org_id = :o",
        ):
            assert refused(await attempt(conn, statement, o=org, u=member)), statement
        hashed = await attempt(conn, "SELECT password_hash FROM users")
        assert hashed.state == DENIED
    async with as_actor(db, seeded, "reviewer") as conn:
        job = "INSERT INTO jobs (job_id, org_id, kind, payload) VALUES (:u, :o, 'k', '{}')"
        assert (await attempt(conn, job, o=org, u=uuid7())).state == DENIED


async def test_a_session_row_cannot_be_labelled_with_another_organisation(db: Database, world: World) -> None:
    mine, theirs = await seed(world), await seed(world)
    member = mine.tenant.users["member"].user_id
    insert = (
        "INSERT INTO auth_sessions (org_id, auth_session_id, user_id, family_id, family_started_at, "
        "token_sha256, expires_at) VALUES (:o, :x, :u, :x, now(), :h, now())"
    )
    async with as_actor(db, mine, "member") as conn:
        own = await attempt(conn, insert, o=mine.tenant.org_id, x=uuid7(), u=member, h=uuid7().hex)
        assert own.rows == 1
        for org in (theirs.tenant.org_id, None):
            assert (await attempt(conn, insert, o=org, x=uuid7(), u=member, h=uuid7().hex)).state == DENIED


async def test_a_platform_admin_sees_content_only_while_a_grant_is_live(db: Database, world: World) -> None:
    seeded = await seed(world)
    content = ("documents", "document_versions", "chunks", "traces", "test_questions", "human_labels")

    async def visible() -> set[str]:
        async with as_actor(db, seeded, "granted_admin") as conn:
            return {
                name
                for name in content
                if (await conn.execute(text(f"SELECT count(*) FROM {name}"))).scalar_one()
            }

    org = seeded.tenant.org_id
    assert await visible() == set(content)
    await world.sql(
        "UPDATE access_grants SET created_at = now() - interval '2 hours', expires_at = now() - interval '1 second' WHERE org_id = :o",
        o=org,
    )
    assert await visible() == set()
    await world.sql(
        "UPDATE access_grants SET expires_at = now() + interval '1 hour' WHERE org_id = :o", o=org
    )
    assert await visible() == set(content)
    await world.sql("UPDATE access_grants SET revoked_at = now() WHERE org_id = :o", o=org)
    assert await visible() == set()


async def test_losing_access_mid_answer_still_leaves_a_record_but_not_the_right_to_read_it(
    db: Database, world: World
) -> None:
    mine, theirs = await seed(world), await seed(world)
    org, member = mine.tenant.org_id, mine.tenant.users["member"]
    await world.sql("DELETE FROM role_assignments WHERE user_id = :u", u=member.user_id)
    await world.sql("UPDATE users SET active = false WHERE user_id = :u", u=member.user_id)
    insert = (
        "INSERT INTO traces (org_id, trace_id, domain_id, user_id, kind, traffic, role, release_id, started_at, "
        "outcome, complete, degraded, total_us, cost_nano, documents, record) VALUES (:o, :x, :d, :u, 'live', "
        "'real', 'live', 'r', now(), 'access_removed', true, false, 1, 0, '{}', '{}')"
    )
    domain = mine.tenant.domain
    async with as_actor(db, mine, "member") as conn:
        assert (await attempt(conn, insert, o=org, x=uuid7(), d=domain, u=member.user_id)).rows == 1
        assert (await conn.execute(text("SELECT count(*) FROM traces"))).scalar_one() == 0
        # Only as themselves, and only in their own organisation.
        colleague = mine.tenant.users["reviewer"].user_id
        assert (await attempt(conn, insert, o=org, x=uuid7(), d=domain, u=colleague)).state == DENIED
        other = theirs.tenant
        blocked = await attempt(conn, insert, o=other.org_id, x=uuid7(), d=other.domain, u=member.user_id)
        assert blocked.state == DENIED


async def test_a_grant_that_expires_mid_transaction_stops_applying(db: Database, world: World) -> None:
    seeded = await seed(world)
    await world.sql(
        "UPDATE access_grants SET expires_at = clock_timestamp() + interval '1 second' WHERE org_id = :o",
        o=seeded.tenant.org_id,
    )
    async with as_actor(db, seeded, "granted_admin") as conn:
        query = text("SELECT count(*) FROM documents")
        assert (await conn.execute(query)).scalar_one() == 1
        await conn.execute(text("SELECT pg_sleep(1.2)"))
        assert (await conn.execute(query)).scalar_one() == 0


def test_the_global_table_list_is_documented() -> None:
    assert all(reason.strip() for reason in global_tables().values())
    assert Path(REPO_ROOT / "platform" / "migrations" / "global_tables.txt").is_file()
