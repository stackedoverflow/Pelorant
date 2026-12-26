"""Real Postgres and SeaweedFS. One throwaway database and bucket per test worker."""

import asyncio
import os
import secrets
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace

import httpx
import pytest
from pelorant_platform.core.app import create_app
from pelorant_platform.core.cli import migrate
from pelorant_platform.core.db import Database
from pelorant_platform.core.passwords import hash_password
from pelorant_platform.core.settings import Settings
from pelorant_platform.files.store import ObjectStore
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from tests.reads_stack import Publisher, Stack, stack
from tests.support import PASSWORD, Api, World, execute_owner, secrets_dir


def pytest_configure(config: pytest.Config) -> None:
    # pytest resets warning filters, so repeat the one in core/tokens.py.
    config.addinivalue_line("filterwarnings", "ignore:EdDSA is deprecated")


@pytest.fixture(scope="session")
def settings() -> Iterator[Settings]:
    name = f"test_platform_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}_{secrets.token_hex(4)}"
    base = replace(Settings.from_env(), secrets_dir=secrets_dir())
    made = replace(base, db_name=name, s3_bucket=name.replace("_", "-"))
    patch = pytest.MonkeyPatch()
    patch.setenv("PELORANT_SECRETS_DIR", str(made.secrets_dir))
    admin_url = replace(base, db_name="postgres").owner_url()
    asyncio.run(execute_owner(admin_url, f"CREATE DATABASE {name}"))
    store = ObjectStore(made)
    try:
        migrate(made.owner_url())
        asyncio.run(store.ensure_bucket())
        yield made
    finally:
        asyncio.run(execute_owner(admin_url, f"DROP DATABASE {name} WITH (FORCE)"))
        for page in store.client.get_paginator("list_objects_v2").paginate(Bucket=store.bucket):
            for item in page.get("Contents", []):
                store.client.delete_object(Bucket=store.bucket, Key=item["Key"])
        store.client.delete_bucket(Bucket=store.bucket)
        patch.undo()


@pytest.fixture
async def db(settings: Settings) -> AsyncIterator[Database]:
    database = Database(settings.app_url())
    yield database
    await database.close()


@pytest.fixture
async def owner(settings: Settings) -> AsyncIterator[AsyncEngine]:
    """For setting up and inspecting only. It bypasses row security, so never test isolation with it."""
    engine = create_async_engine(settings.owner_url(), poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture(scope="session")
def password_hash() -> str:
    return asyncio.run(hash_password(PASSWORD))


@pytest.fixture
def world(owner: AsyncEngine, settings: Settings, password_hash: str) -> World:
    return World(owner, settings, password_hash)


@pytest.fixture
async def api(settings: Settings) -> AsyncIterator[Api]:
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://platform.test") as client:
        yield Api(client)
    await app.state.services.db.close()


@pytest.fixture(scope="session")
def programs(settings: Settings) -> Iterator[Stack]:
    """The real gateway and model layer, started once per test worker."""
    with stack(settings) as running:
        yield running


@pytest.fixture
async def reader(programs: Stack, settings: Settings, world: World) -> AsyncIterator[Publisher]:
    """The platform pointed at the running model layer, with a way to publish and ask."""
    app = create_app(replace(settings, models_url=programs.models))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        yield Publisher(programs, world, Api(client))
    await app.state.services.db.close()
