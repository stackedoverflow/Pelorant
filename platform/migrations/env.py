"""Alembic environment. Migrations run as pelorant_owner, never as the service role."""

import asyncio

from alembic import context
from pelorant_platform.core.settings import Settings
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

# Outside `public`, so the schema there is exactly contracts/schema.sql and the
# blanket grants in it never reach Alembic's table.
VERSION_SCHEMA = "alembic"


def _run(connection: Connection) -> None:
    connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {VERSION_SCHEMA}"))
    connection.commit()
    context.configure(connection=connection, version_table_schema=VERSION_SCHEMA)
    with context.begin_transaction():
        context.run_migrations()


async def _main() -> None:
    url = context.config.attributes.get("url") or Settings.from_env().owner_url()
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run)
    finally:
        await engine.dispose()


asyncio.run(_main())
