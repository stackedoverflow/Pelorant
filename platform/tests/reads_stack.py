"""The real gateway and the real model layer as programs, so the traces read in tests are the ones
they write. Only the model is stubbed: the model layer's own stub connection, which costs nothing.

Publishing and indexing are not built in the platform, so documents and releases are written here,
the way gateway/tests/it/world.rs writes them.
"""

import asyncio
import hashlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx
import rfc8785
from pelorant_platform.core.settings import REPO_ROOT, Settings

from tests.support import Api, Tenant, User, World

QDRANT = "http://127.0.0.1:56333"
NAMESPACE = uuid.UUID("6f1d6f3e-6a55-5c38-9a35-1f0f3a1c7d21")
DIMENSIONS = 16
PROMPT = (REPO_ROOT / "prompts" / "answer.v1.md").read_text(encoding="utf-8")
_MODELS_CONFIG = f"""
[jobs]
answer = "stub"
embed = "stub"
rerank = "stub"
[spend]
lifetime_limit = 0
[budgets]
other = 0
[connections.stub]
provider = "stub"
adapter = "stub"
model = "stub-1"
family = "stub"
hosted = false
pinned = true
features = ["stream", "schema", "temperature", "reasoning", "batch"]
dimensions = {DIMENSIONS}
"""


def manifest(
    *, threshold: int = 300_000, budget: int = 1_000, keep: int = 8, revision: str = "1", output: int = 200
) -> dict[str, Any]:
    model = {"provider": "stub", "model": "stub-1", "revision": revision}
    return {
        "schema_version": 1,
        "documents": [],
        "parser": {"name": "fixture", "version": "1", "settings": {}},
        "chunker": {"name": "fixture", "version": "1", "max_tokens": 400, "overlap_tokens": 0},
        "embedding": {**model, "dimensions": DIMENSIONS},
        "sparse": {"name": "bm25", "k1_milli": 1200, "b_milli": 750, "language": "english"},
        "index_settings": {"dense_limit": 10, "keyword_limit": 10, "hnsw_ef": 64},
        "fusion": {"dense_weight_bp": 5000, "keyword_weight_bp": 5000, "k": 60},
        "reranker": {**model, "keep": keep, "degraded_policy": "answer"},
        "prompt": {"prompt_id": "answer.v1", "sha256": hashlib.sha256(PROMPT.encode()).hexdigest()},
        "generation": {**model, "reasoning": "none", "max_output_tokens": output},
        "refusal_threshold": threshold,
        "token_budget": budget,
    }


def _port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _binary(name: str) -> Path:
    """The program, built first when it is missing or older than its source."""
    if given := os.environ.get("PELORANT_BIN_DIR"):
        return Path(given) / name
    path = REPO_ROOT / "target" / "debug" / name
    sources = (REPO_ROOT / part for part in ("gateway/src", "models/src"))
    newest = max(f.stat().st_mtime for folder in sources for f in folder.rglob("*.rs"))
    if path.is_file() and path.stat().st_mtime >= newest:
        return path
    cargo = shutil.which("cargo")
    if cargo is None:
        raise RuntimeError(f"{path} is missing or old, and cargo isn't on PATH to build it.")
    build = [
        str(REPO_ROOT / "scripts" / "heavy"),
        cargo,
        "build",
        "-q",
        "-j",
        "6",
        "-p",
        "pelorant-gateway",
        "-p",
        "pelorant-models",
    ]
    subprocess.run(build, cwd=REPO_ROOT, check=True)  # noqa: S603
    return path


def _wait(url: str, program: subprocess.Popen[bytes]) -> None:
    for _ in range(600):
        if program.poll() is not None:
            raise RuntimeError(f"a program stopped at start with code {program.returncode}")
        try:
            if httpx.get(url).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.1)
    raise RuntimeError(f"nothing answered at {url}")


@dataclass
class Stack:
    settings: Settings
    gateway: str
    models: str
    collection: str

    def qdrant(self, method: str, path: str, body: object = None) -> None:
        reply = httpx.request(
            method,
            f"{QDRANT}/collections/{self.collection}{path}",
            headers={"api-key": self.settings.secret("qdrant_key")},
            json=body,
            timeout=30,
        )
        reply.raise_for_status()

    def embed(self, text: str) -> list[float]:
        reply = httpx.post(
            f"{self.models}/v1/embed",
            headers={"Authorization": f"Bearer {self.settings.secret('models_token')}"},
            json={
                "request_id": str(uuid7()),
                "purpose": "eval",
                "kind": "document",
                "texts": [text],
                "deadline_ms": 10_000,
            },
        )
        reply.raise_for_status()
        vectors: list[list[float]] = reply.json()["vectors"]
        return vectors[0]


@contextmanager
def stack(settings: Settings, between: Callable[[str], str] | None = None) -> Iterator[Stack]:
    """Both programs on free ports, using the test database and bucket. `between` is given the
    model layer's address and returns the one the gateway is to call instead."""
    collection = f"test_platform_{uuid7().hex}"
    with tempfile.TemporaryDirectory() as folder:
        config = Path(folder) / "models.toml"
        config.write_text(_MODELS_CONFIG)
        # The token file the platform reads, so the services agree without a copy of it being made.
        token = settings.secrets_dir / "models_token"
        models_at, gateway_at = f"127.0.0.1:{_port()}", f"127.0.0.1:{_port()}"
        keys = {
            "PELORANT_DATABASE_PASSWORD_FILE": "postgres_app",
            "PELORANT_QDRANT_KEY_FILE": "qdrant_key",
            "PELORANT_S3_ACCESS_FILE": "s3_access",
            "PELORANT_S3_SECRET_FILE": "s3_secret",
            "PELORANT_OBJECT_MASTER_KEY_FILE": "object_master_key",
            "PELORANT_TOKEN_PUBLIC_KEY_FILE": "token_public",
        }
        # Each program gets only what it needs: nothing from this shell, so no key can leak in.
        programs: list[subprocess.Popen[bytes]] = []
        log = (Path(folder) / "programs.log").open("wb")
        try:
            programs.append(
                subprocess.Popen(  # noqa: S603
                    [_binary("pelorant-models")],
                    env={
                        "PELORANT_MODELS_ADDR": models_at,
                        "PELORANT_MODELS_CONFIG": str(config),
                        "PELORANT_SPEND_DIR": folder,
                        "PELORANT_SPEND_INIT": "yes",
                        "MODELS_TOKEN_FILE": str(token),
                    },
                    stdout=log,
                    stderr=log,
                )
            )
            _wait(f"http://{models_at}/healthz", programs[0])
            answering = f"http://{models_at}"
            if between is not None:
                answering = between(answering)
            programs.append(
                subprocess.Popen(  # noqa: S603
                    [_binary("pelorant-gateway")],
                    env={
                        **{name: str(settings.secrets_dir / file) for name, file in keys.items()},
                        "PELORANT_GATEWAY_ADDR": gateway_at,
                        "PELORANT_DATABASE_URL": f"postgres://pelorant_app@{settings.db_host}:{settings.db_port}/{settings.db_name}",
                        "PELORANT_DATABASE_CONNECTIONS": "3",
                        "PELORANT_QDRANT_URL": "http://127.0.0.1:56334",
                        "PELORANT_S3_URL": settings.s3_endpoint,
                        "PELORANT_S3_BUCKET": settings.s3_bucket,
                        "PELORANT_MODELS_URL": answering,
                        "MODELS_TOKEN_FILE": str(token),
                    },
                    stdout=log,
                    stderr=log,
                )
            )
            _wait(f"http://{gateway_at}/healthz", programs[1])
            made = Stack(settings, f"http://{gateway_at}", f"http://{models_at}", collection)
            sparse = {"keyword": {"modifier": "idf"}}
            made.qdrant(
                "PUT",
                "",
                {"vectors": {"dense": {"size": DIMENSIONS, "distance": "Cosine"}}, "sparse_vectors": sparse},
            )
            for name, kind in (
                ("tenant", {"type": "keyword", "is_tenant": True}),
                *((n, "keyword") for n in ("index_id", "access", "document_id", "version")),
                *((n, "integer") for n in ("effective_from", "effective_to")),
            ):
                made.qdrant("PUT", "/index?wait=true", {"field_name": name, "field_schema": kind})
            try:
                yield made
            finally:
                made.qdrant("DELETE", "")
        finally:
            for program in reversed(programs):
                program.terminate()
                try:
                    program.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    program.kill()
                    program.wait()
            log.close()


@dataclass(frozen=True)
class Document:
    document_id: UUID
    chunk_id: str
    title: str
    text: str


@dataclass
class Organisation:
    """A tenant with two groups, documents in its first domain and a live release."""

    tenant: Tenant
    staff: UUID
    managers: UUID
    release_id: str = ""
    documents: dict[str, Document] = field(default_factory=dict)

    @property
    def base(self) -> str:
        return f"/organisations/{self.tenant.org_id}/domains/{self.tenant.domain}"

    def user(self, role: str) -> User:
        return self.tenant.users[role]


class Publisher:
    def __init__(self, stack: Stack, world: World, api: Api) -> None:
        self.stack = stack
        self.world = world
        self.api = api

    async def organisation(self, texts: Sequence[tuple[str, str, str]] | None = None) -> Organisation:
        """`texts` holds title, text and who may read it: "staff" or "managers".

        Everyone with a role is in the staff group; `manager` is a member who is in both.
        """
        tenant = await self.world.tenant()
        made = Organisation(tenant, uuid7(), uuid7())
        org = tenant.org_id
        tenant.users["manager"] = await self.world.user(org)
        await self.world.role(tenant.users["manager"], "member", tenant.domain)
        for group, name, users in (
            (made.staff, "All staff", tenant.users.values()),
            (made.managers, "Managers", [tenant.users["manager"]]),
        ):
            await self.world.sql(
                "INSERT INTO groups (org_id, group_id, name) VALUES (:o, :g, :n)", o=org, g=group, n=name
            )
            for user in users:
                await self.world.sql(
                    "INSERT INTO group_members (org_id, group_id, user_id) VALUES (:o, :g, :u)",
                    o=org,
                    g=group,
                    u=user.user_id,
                )
        await self.world.sql(
            "INSERT INTO prompts (org_id, prompt_id, sha256, body) VALUES (:o, 'answer.v1', :h, :b)",
            o=org,
            h=hashlib.sha256(PROMPT.encode()).hexdigest(),
            b=PROMPT,
        )
        await self.world.sql(
            "INSERT INTO indexes (org_id, domain_id, index_id, collection, state) VALUES (:o, :d, 'ix', :c, 'ready')",
            o=org,
            d=tenant.domain,
            c=self.stack.collection,
        )
        for title, body, readers in texts or (
            ("Leave", "How many weeks of parental leave do staff get? 18 weeks.", "staff"),
            ("Travel", "Travel costs are paid back within 30 days of a claim.", "staff"),
            ("Salary bands", "The salary band for a manager starts at 90000.", "managers"),
        ):
            await self.document(made, title, body, made.staff if readers == "staff" else made.managers)
        made.release_id = await self.release(made, 1, manifest())
        await self.world.sql(
            "INSERT INTO domain_traffic (org_id, domain_id, live_release) VALUES (:o, :d, :r)",
            o=org,
            d=tenant.domain,
            r=made.release_id,
        )
        return made

    async def document(self, org: Organisation, title: str, body: str, group: UUID) -> Document:
        tenant = org.tenant
        document_id = uuid7()
        chunk_id = hashlib.sha256(f"{document_id}:1:fixture:fixture:0".encode()).hexdigest()[:32]
        digest = hashlib.sha256(body.encode()).hexdigest()
        ids = {"o": tenant.org_id, "d": tenant.domain, "doc": document_id}
        await self.world.sql(
            "INSERT INTO documents (org_id, document_id, domain_id, external_id, title, family, access_groups) "
            "VALUES (:o, :doc, :d, :t, :t, :t, :g)",
            **ids,
            t=title,
            g=[group],
        )
        await self.world.sql(
            "INSERT INTO document_versions (org_id, document_id, version, content_sha256, media_type, bytes, effective_from) "
            "VALUES (:o, :doc, '1', :h, 'text/plain', :n, '2020-01-01')",
            o=tenant.org_id,
            doc=document_id,
            h=digest,
            n=len(body),
        )
        await self.world.sql(
            "INSERT INTO chunks (org_id, chunk_id, domain_id, document_id, version, parser, chunker, ordinal, text, spans, page, tokens, content_sha256) "
            "VALUES (:o, :c, :d, :doc, '1', 'fixture', 'fixture', 0, :body, CAST(:spans AS jsonb), 1, :n, :h)",
            **ids,
            c=chunk_id,
            body=body,
            spans=json.dumps([{"start": 0, "end": len(body)}]),
            n=len(body.split()),
            h=digest,
        )
        payload = {
            "tenant": f"{tenant.org_id}:{tenant.domain}",
            "org_id": str(tenant.org_id),
            "domain_id": str(tenant.domain),
            "index_id": "ix",
            "document_id": str(document_id),
            "version": "1",
            "chunk_id": chunk_id,
            "access": [str(group)],
            "effective_from": 18262,
        }
        keyword = {
            "text": body,
            "model": "qdrant/bm25",
            "options": {"k": 1.2, "b": 0.75, "language": "english"},
        }
        vector = await asyncio.to_thread(self.stack.embed, body)
        point = {
            "id": str(uuid.uuid5(NAMESPACE, f"ix:{chunk_id}")),
            "vector": {"dense": vector, "keyword": keyword},
            "payload": payload,
        }
        await asyncio.to_thread(self.stack.qdrant, "PUT", "/points?wait=true", {"points": [point]})
        org.documents[title] = Document(document_id, chunk_id, title, body)
        return org.documents[title]

    async def release(self, org: Organisation, number: int, made: dict[str, Any]) -> str:
        made = {
            **made,
            "documents": [
                {"document_id": str(d.document_id), "version": "1", "content_sha256": hashlib.sha256(d.text.encode()).hexdigest()}
                for d in sorted(org.documents.values(), key=lambda d: str(d.document_id))
            ],
        }  # fmt: skip
        release_id = hashlib.sha256(rfc8785.dumps(made)).hexdigest()
        await self.world.sql(
            "INSERT INTO releases (org_id, domain_id, release_id, config_id, index_id, number, manifest) "
            "VALUES (:o, :d, :r, :r, 'ix', :n, CAST(:m AS jsonb))",
            o=org.tenant.org_id,
            d=org.tenant.domain,
            r=release_id,
            n=number,
            m=json.dumps(made),
        )
        return release_id

    async def switch(self, org: Organisation, release_id: str) -> None:
        await self.world.sql(
            "UPDATE domain_traffic SET live_release = :r WHERE org_id = :o AND domain_id = :d",
            r=release_id,
            o=org.tenant.org_id,
            d=org.tenant.domain,
        )

    async def ask(self, org: Organisation, role: str, question: str, **fields: str) -> str:
        """Ask the gateway as this person and wait for the stored record. Returns the trace ID."""
        token = (await self.api.sign_in(org.user(role).email))["gateway_token"]
        async with httpx.AsyncClient(timeout=60) as client:
            reply = await client.post(
                f"{self.stack.gateway}/v1/ask",
                headers={"Authorization": f"Bearer {token}"},
                json={"domain_id": str(org.tenant.domain), "question": question, **fields},
            )
        assert reply.status_code == 200, reply.text
        # Shown only when a test fails: a busy machine can make the gateway answer in a degraded way.
        print(reply.text.rstrip().rsplit("\n\n", 1)[-1])
        accepted = next(b for b in reply.text.split("\n\n") if b.startswith("event: accepted"))
        trace_id: str = json.loads(accepted.split("data: ", 1)[1])["trace_id"]
        # The record is written after the answer is sent.
        for _ in range(200):
            found = await self.world.sql("SELECT 1 FROM traces WHERE trace_id = :t", t=UUID(trace_id))
            if found:
                return trace_id
            await asyncio.sleep(0.05)
        raise AssertionError(f"no record was written for {trace_id}")
