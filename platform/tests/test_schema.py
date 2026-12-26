"""The migrated database and contracts/schema.sql must have the same catalog."""

# ruff: noqa: S608  table names come from the database catalog, never from input

import secrets
from dataclasses import replace
from typing import Any

from pelorant_platform.core.settings import Settings
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.support import execute_owner

_PUBLIC = "n.nspname = 'public'"
CATALOG = {
    "tables": f"SELECT c.relname, c.relkind::text, c.relrowsecurity, c.relforcerowsecurity, pg_get_userbyid(c.relowner), "
    f"c.relacl::text FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE {_PUBLIC}",
    "columns": f"SELECT c.relname, a.attnum, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, "
    f"pg_get_expr(d.adbin, d.adrelid), a.attacl::text FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
    f"JOIN pg_namespace n ON n.oid = c.relnamespace LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum "
    f"WHERE {_PUBLIC} AND a.attnum > 0 AND NOT a.attisdropped AND c.relkind = 'r'",
    "constraints": f"SELECT c.conrelid::regclass::text, c.conname, pg_get_constraintdef(c.oid) FROM pg_constraint c "
    f"JOIN pg_namespace n ON n.oid = c.connamespace WHERE {_PUBLIC}",
    "indexes": "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'",
    "policies": "SELECT tablename, policyname, permissive, roles::text, cmd, qual, with_check FROM pg_policies",
    "functions": f"SELECT p.proname, pg_get_functiondef(p.oid), pg_get_userbyid(p.proowner), p.proacl::text "
    f"FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE {_PUBLIC}",
    "triggers": "SELECT tgrelid::regclass::text, pg_get_triggerdef(oid) FROM pg_trigger WHERE NOT tgisinternal",
    "schema": "SELECT nspname, nspacl::text FROM pg_namespace WHERE nspname = 'public'",
}


async def catalog(url: URL) -> dict[str, set[tuple[Any, ...]]]:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            return {name: {tuple(r) for r in await conn.execute(text(q))} for name, q in CATALOG.items()}
    finally:
        await engine.dispose()


async def test_migrations_produce_exactly_the_contract_schema(settings: Settings) -> None:
    name = f"test_platform_contract_{secrets.token_hex(4)}"
    admin_url = replace(settings, db_name="postgres").owner_url()
    loaded = replace(settings, db_name=name)
    await execute_owner(admin_url, f"CREATE DATABASE {name}")
    try:
        engine = create_async_engine(loaded.owner_url(), poolclass=NullPool)
        async with engine.begin() as conn:
            raw = (await conn.get_raw_connection()).driver_connection
            assert raw is not None
            await raw.execute((settings.contracts_dir / "schema.sql").read_text(encoding="utf-8"))
        await engine.dispose()
        expected, actual = await catalog(loaded.owner_url()), await catalog(settings.owner_url())
        for part in CATALOG:
            assert actual[part] == expected[part], part
        assert len(expected["tables"]) > 25
        assert len(expected["policies"]) > 90
        # The comparison must be able to fail: change one policy and expect a difference.
        await execute_owner(loaded.owner_url(), "DROP POLICY tenant ON domains")
        assert (await catalog(loaded.owner_url()))["policies"] != actual["policies"]
    finally:
        await execute_owner(admin_url, f"DROP DATABASE {name} WITH (FORCE)")
