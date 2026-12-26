"""Scope is verified, local to one transaction, and can't leak through the pool."""

import ast
import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest
from pelorant_platform.core.db import Database
from pelorant_platform.core.scope import Scope, SystemScope, _issue
from pelorant_platform.core.settings import REPO_ROOT, Settings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.support import World

SETTINGS = ("pelorant.org", "pelorant.user", "pelorant.system", "pelorant.groups")
_READ = text("SELECT " + ", ".join(f"current_setting('{s}', true)" for s in SETTINGS) + ", pg_backend_pid()")


@pytest.fixture
async def single(settings: Settings) -> Any:
    """A pool of exactly one connection, so every use is a reuse."""
    database = Database(settings.app_url(), pool_size=1, max_overflow=0)
    yield database
    await database.close()


async def leftover(database: Database) -> tuple[list[str], int]:
    """What the pooled connection still carries, read without setting anything."""
    async with database._engine.connect() as conn:
        row = (await conn.execute(_READ)).one()
    return [v for v in row[:4] if v], row[4]


async def pid(conn: AsyncConnection) -> int:
    value: int = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
    return value


async def test_a_session_carries_its_scope_and_leaves_nothing_behind(single: Database) -> None:
    user, org = uuid7(), uuid7()
    async with single.session(_issue(user, org)) as conn:
        row = (await conn.execute(_READ)).one()
        assert list(row[:4]) == [str(org), str(user), "", ""]
    assert await leftover(single) == ([], row[4])


async def test_nothing_is_left_after_an_error(single: Database) -> None:
    used: list[int] = []

    async def failing_handler() -> None:
        async with single.session(_issue(uuid7(), uuid7())) as conn:
            used.append(await pid(conn))
            raise RuntimeError("handler failed")

    with pytest.raises(RuntimeError):
        await failing_handler()
    assert await leftover(single) == ([], used[0])


async def test_nothing_is_left_after_a_job_or_eval_session(single: Database) -> None:
    group = uuid7()
    async with single.system_session(SystemScope(uuid7(), (group,))) as conn:
        row = (await conn.execute(_READ)).one()
        assert list(row[2:4]) == ["on", str(group)]
    assert (await leftover(single))[0] == []


async def test_nothing_is_left_after_a_cancelled_request(single: Database) -> None:
    started = asyncio.Event()

    async def request() -> None:
        async with single.session(_issue(uuid7(), uuid7())) as conn:
            await conn.execute(text("SELECT 1"))
            started.set()
            await conn.execute(text("SELECT pg_sleep(30)"))

    task = asyncio.create_task(request())
    await started.wait()
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # The only pool slot must be usable again, and clean.
    assert (await asyncio.wait_for(leftover(single), 5))[0] == []
    async with single.session(_issue(uuid7(), None)) as conn:
        assert (await conn.execute(_READ)).one()[0] == ""


async def test_the_next_tenant_on_the_same_connection_sees_only_its_own(
    single: Database, world: World
) -> None:
    first, second = await world.tenant(), await world.tenant()
    seen = []
    for tenant in (first, second, first):
        async with single.session(_issue(tenant.users["org_admin"].user_id, tenant.org_id)) as conn:
            seen.append({r[0] for r in await conn.execute(text("SELECT org_id FROM domains"))})
    assert seen == [{first.org_id}, {second.org_id}, {first.org_id}]


async def test_a_scope_cannot_be_made_or_changed_by_a_caller(db: Database) -> None:
    with pytest.raises(TypeError):
        Scope(uuid7(), uuid7(), proof=object())
    scope = _issue(uuid7(), uuid7())
    with pytest.raises(AttributeError):
        scope.org_id = uuid7()
    with pytest.raises(TypeError):
        async with db.session(SystemScope(uuid7())):  # type: ignore[arg-type]
            pass
    with pytest.raises(TypeError):
        async with db.system_session(scope):  # type: ignore[arg-type]
            pass
    with pytest.raises(ValueError, match="at least one group"):
        async with db.system_session(SystemScope(uuid7(), ())):
            pass


def _uses(name: str) -> set[str]:
    """Product modules that import or call `name`."""
    root = REPO_ROOT / "platform" / "src" / "pelorant_platform"
    found = set()
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            imported = isinstance(node, ast.ImportFrom) and any(a.name == name for a in node.names)
            attribute = isinstance(node, ast.Attribute) and node.attr == name
            if imported or attribute:
                found.add(Path(path).relative_to(root).as_posix())
    return found


def test_only_verification_code_issues_scopes_and_only_workers_act_as_the_system() -> None:
    assert _uses("_issue") == {"core/auth.py", "core/context.py"}
    assert _uses("Scope") <= {"core/db.py"}
    assert _uses("SystemScope") == {"core/db.py", "core/jobs.py"}
    assert _uses("system_session") == {"core/jobs.py"}
