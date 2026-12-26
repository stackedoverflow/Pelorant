"""Builders shared by the tests. Fixtures are in conftest.py."""

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx
from pelorant_platform.core.settings import REPO_ROOT, Settings
from pelorant_platform.files.store import new_wrapped_key
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

PASSWORD = "correct horse battery staple"


def secrets_dir() -> Path:
    """The running stack's secrets. A git worktree has none of its own: they're in the main checkout."""
    if given := os.environ.get("PELORANT_SECRETS_DIR"):
        return Path(given)
    local = REPO_ROOT / ".data" / "secrets"
    if local.is_dir():
        return local
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],  # noqa: S607
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return Path(common).parent / ".data" / "secrets"


async def execute_owner(url: URL, *statements: str) -> None:
    engine = create_async_engine(url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            for statement in statements:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


@dataclass(frozen=True)
class User:
    user_id: UUID
    email: str
    org_id: UUID | None


@dataclass
class Tenant:
    org_id: UUID
    domain: UUID
    other_domain: UUID
    users: dict[str, User] = field(default_factory=dict)


class World:
    def __init__(self, engine: AsyncEngine, settings: Settings, password_hash: str) -> None:
        self.engine = engine
        self.settings = settings
        self.password_hash = password_hash

    async def sql(self, statement: str, **values: object) -> list[Any]:
        async with self.engine.begin() as conn:
            result = await conn.execute(text(statement), values)
            return list(result) if result.returns_rows else []

    async def scalar(self, statement: str, **values: object) -> Any:
        return (await self.sql(statement, **values))[0][0]

    async def user(self, org_id: UUID | None) -> User:
        user = User(uuid7(), f"u-{uuid7().hex}@example.test", org_id)
        await self.sql(
            "INSERT INTO users (user_id, org_id, email, name, password_hash, platform_admin) "
            "VALUES (:u, :o, :e, 'Test person', :h, :p)",
            u=user.user_id,
            o=org_id,
            e=user.email,
            h=self.password_hash,
            p=org_id is None,
        )
        return user

    async def domain(self, org_id: UUID) -> UUID:
        domain_id = uuid7()
        await self.sql(
            "INSERT INTO domains (org_id, domain_id, slug, name) VALUES (:o, :d, :s, 'Domain')",
            o=org_id,
            d=domain_id,
            s=f"d-{domain_id.hex}",
        )
        return domain_id

    async def role(self, user: User, role: str, domain_id: UUID | None = None) -> None:
        await self.sql(
            "INSERT INTO role_assignments (org_id, user_id, role, domain_id) VALUES (:o, :u, :r, :d)",
            o=user.org_id,
            u=user.user_id,
            r=role,
            d=domain_id,
        )

    async def tenant(self) -> Tenant:
        """An organisation with two domains and one person per role; non-admins sit in the first domain."""
        org_id = uuid7()
        await self.sql(
            "INSERT INTO orgs (org_id, slug, name, data_key_wrapped) VALUES (:o, :s, 'Organisation', :k)",
            o=org_id,
            s=f"o-{org_id.hex}",
            k=new_wrapped_key(self.settings.key("object_master_key"), org_id),
        )
        tenant = Tenant(org_id, await self.domain(org_id), await self.domain(org_id))
        for role in ("org_admin", "domain_owner", "reviewer", "member"):
            tenant.users[role] = await self.user(org_id)
            await self.role(tenant.users[role], role, None if role == "org_admin" else tenant.domain)
        return tenant

    async def grant(self, tenant: Tenant, admin: User) -> UUID:
        grant_id = uuid7()
        await self.sql(
            "INSERT INTO access_grants (org_id, grant_id, admin_id, granted_by, reason, expires_at) "
            "VALUES (:o, :g, :a, :by, 'support', now() + interval '1 hour')",
            o=tenant.org_id,
            g=grant_id,
            a=admin.user_id,
            by=tenant.users["org_admin"].user_id,
        )
        return grant_id


class Api:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def sign_in(self, email: str, password: str = PASSWORD) -> dict[str, Any]:
        response = await self.client.post("/auth/sign-in", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        data: dict[str, Any] = response.json()
        return data

    async def headers(self, user: User) -> dict[str, str]:
        return {"Authorization": f"Bearer {(await self.sign_in(user.email))['access_token']}"}

    async def call(
        self, method: str, url: str, headers: dict[str, str], body: object = None
    ) -> httpx.Response:
        content = None if body is None else json.dumps(body)
        return await self.client.request(
            method, url, headers={**headers, "Content-Type": "application/json"}, content=content
        )
