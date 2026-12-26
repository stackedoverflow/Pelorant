"""What the ingestion tests share: a model layer of their own with stub connections (never the
running one), a queue that can open job sessions, files made by hand, and a person's API."""

import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from assay_platform.core.app import create_app
from assay_platform.core.db import Database
from assay_platform.core.jobs import Job, JobWorker
from assay_platform.core.scope import SystemScope
from assay_platform.core.settings import REPO_ROOT, Settings
from assay_platform.files.store import ObjectStore
from assay_platform.ingest.models import ModelLayer
from assay_platform.ingest.work import Services, run_one
from assay_platform.store.vectors import Vectors, collection_name
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.support import Api, Tenant, User, World

QDRANT = "http://127.0.0.1:56333"
DIMENSIONS = 64
MODELS_BINARY = REPO_ROOT / "target" / "debug" / "assay-models"


class Queue(JobWorker):
    """The queue with the one method the worker still needs from core/jobs.py (it is in no file
    this work owns). This is that method, word for word."""

    def session(self, job: Job) -> AbstractAsyncContextManager[AsyncConnection]:
        if job.org_id is None:
            raise ValueError("this job belongs to no organisation")
        return self._db.system_session(SystemScope(job.org_id))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
    return port


@dataclass(frozen=True)
class StubModels:
    url: str
    model: str
    log: Path

    @property
    def collection(self) -> str:
        return collection_name("stub", self.model, DIMENSIONS)


@pytest.fixture(scope="session")
def stub_models(settings: Settings) -> Iterator[StubModels]:
    if not MODELS_BINARY.exists():
        pytest.skip("build the model layer first: cargo build -p assay-models")
    folder = Path(tempfile.mkdtemp())
    model = f"stub-{secrets.token_hex(4)}"  # its own Qdrant collection, on a shared Qdrant
    (folder / "models.toml").write_text(
        '[jobs]\nanswer = "stub"\nembed = "stub"\nrerank = "stub"\n[spend]\nlifetime_limit = 0\n'
        '[budgets]\nother = 0\nembeddings = 0\n[connections.stub]\nprovider = "stub"\nadapter = "stub"\n'
        f'model = "{model}"\nfamily = "stub"\nhosted = false\npinned = true\n'
        f'features = ["stream", "schema", "temperature", "reasoning", "batch"]\ndimensions = {DIMENSIONS}\n'
    )
    port = free_port()
    log = folder / "models.log"
    with log.open("wb") as out:
        process = subprocess.Popen(  # noqa: S603 (our own binary)
            [str(MODELS_BINARY)],
            env={
                "MODELS_TOKEN": settings.secret("models_token"),
                "ASSAY_MODELS_CONFIG": str(folder / "models.toml"),
                "ASSAY_MODELS_ADDR": f"127.0.0.1:{port}",
                "ASSAY_SPEND_DIR": str(folder),
                "ASSAY_SPEND_INIT": "yes",
            },
            stdout=out,
            stderr=out,
        )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(f"{url}/healthz", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    made = StubModels(url, model, log)
    patch = pytest.MonkeyPatch()
    patch.setenv("ASSAY_MODELS_URL", url)
    patch.setenv("ASSAY_QDRANT_URL", QDRANT)
    patch.setenv("ASSAY_S3_BUCKET", settings.s3_bucket)
    patch.setenv("ASSAY_DB_NAME", settings.db_name)
    try:
        yield made
    finally:
        patch.undo()
        process.terminate()
        process.wait(10)
        QdrantClient(
            url=QDRANT, api_key=settings.secret("qdrant_key"), check_compatibility=False
        ).delete_collection(made.collection)
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def qdrant(settings: Settings) -> QdrantClient:
    return QdrantClient(url=QDRANT, api_key=settings.secret("qdrant_key"), check_compatibility=False)


class Embeds(ModelLayer):
    """The real client, counting what it sends."""

    sent: list[str]

    async def embed(self, texts: list[str], **more: Any) -> list[list[float]]:
        self.sent += texts
        return await super().embed(texts, **more)


@pytest.fixture
async def services(settings: Settings, stub_models: StubModels, db: Database) -> AsyncIterator[Services]:
    vectors = Vectors(QDRANT, settings.secret("qdrant_key"))
    models = Embeds(stub_models.url, settings.secret("models_token"))
    models.sent = []
    yield Services(Queue(db), ObjectStore(settings), vectors, models)
    await vectors.close()


def run_worker(
    settings: Settings, models: StubModels, *, crash: str | None = None, embed_log: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the worker command until nothing is waiting, or until it kills itself."""
    env = os.environ | {
        "ASSAY_SECRETS_DIR": str(settings.secrets_dir),
        "ASSAY_DB_NAME": settings.db_name,
        "ASSAY_S3_BUCKET": settings.s3_bucket,
        "ASSAY_MODELS_URL": models.url,
        "ASSAY_QDRANT_URL": QDRANT,
        "ASSAY_TEST_ONCE": "1",
        "ASSAY_TEST_CRASH": crash or "",
        "ASSAY_TEST_EMBED_LOG": str(embed_log or ""),
    }
    return subprocess.run(  # noqa: S603 (our own script)
        [sys.executable, str(Path(__file__).with_name("ingest_worker.py"))],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


async def drain(services: Services) -> None:
    """Do every waiting job."""
    while await run_one(services):
        pass


@pytest.fixture
async def app_api(settings: Settings, stub_models: StubModels) -> AsyncIterator[Api]:
    app = create_app(replace(settings, models_url=stub_models.url))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://platform.test", timeout=60) as client:
        yield Api(client)
    if hasattr(app.state, "ingest"):
        await app.state.ingest.vectors.close()
    await app.state.services.db.close()


@dataclass
class Domain:
    """One organisation's domain, two access groups and its people, signed in."""

    api: Api
    world: World
    tenant: Tenant
    staff: str  # a group the member is in
    managers: str  # a group the member is not in
    owner: dict[str, str]
    admin: dict[str, str]
    member: dict[str, str]

    @property
    def url(self) -> str:
        return f"/organisations/{self.tenant.org_id}/domains/{self.tenant.domain}"

    async def get(self, path: str, who: dict[str, str] | None = None) -> Any:
        response = await self.api.client.get(self.url + path, headers=who or self.owner)
        assert response.status_code == 200, response.text
        return response.json()

    async def post(
        self, path: str, body: object, who: dict[str, str] | None = None, status: int = 200
    ) -> Any:
        response = await self.api.call("POST", self.url + path, who or self.owner, body)
        assert response.status_code == status, response.text
        return response.json()

    async def upload(
        self,
        name: str,
        data: bytes,
        groups: list[str] | None = None,
        who: dict[str, str] | None = None,
        **fields: str,
    ) -> httpx.Response:
        return await self.api.client.post(
            self.url + "/documents",
            headers=who or self.owner,
            files={"file": (name, data)},
            data={"access_groups": groups or [self.staff], **fields},
        )

    async def add(self, name: str, data: str | bytes, **more: Any) -> str:
        response = await self.upload(name, data.encode() if isinstance(data, str) else data, **more)
        assert response.status_code in (200, 202), response.text
        document_id: str = response.json()["document_id"]
        return document_id

    async def release(self, services: Services, note: str = "", **changes: object) -> dict[str, Any]:
        made = await self.post("/releases", {"note": note, "changes": changes}, status=202)
        await drain(services)
        got: dict[str, Any] = await self.get(f"/releases/{made['release_id']}")
        return got


async def make_domain(api: Api, world: World) -> Domain:
    tenant = await world.tenant()
    admin = await api.headers(tenant.users["org_admin"])
    groups = []
    for name in ("All staff", "Managers"):
        made = await api.call("POST", f"/organisations/{tenant.org_id}/groups", admin, {"name": name})
        assert made.status_code == 201, made.text
        groups.append(made.json()["id"])
    member: User = tenant.users["member"]
    joined = await api.call(
        "PUT", f"/organisations/{tenant.org_id}/groups/{groups[0]}/members/{member.user_id}", admin
    )
    assert joined.status_code == 204, joined.text
    return Domain(
        api,
        world,
        tenant,
        groups[0],
        groups[1],
        await api.headers(tenant.users["domain_owner"]),
        admin,
        await api.headers(member),
    )


@pytest.fixture
async def domain(app_api: Api, world: World) -> Domain:
    return await make_domain(app_api, world)


# Files made by hand ----------------------------------------------------------


def pdf(*pages: list[tuple[str, str]] | str) -> bytes:
    """A small PDF. A page is lines of (style, text); style is "", "white", "invisible", "tiny" or
    "picture" (a large grey image, standing for a scan)."""
    objects: list[bytes] = [b"", b"", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    kids = []
    for page in pages:
        lines = [("", t) for t in page.split("\n")] if isinstance(page, str) else page
        stream, y = [], 780
        for style, said in lines:
            if style == "picture":
                stream.append("q 500 0 0 600 40 100 cm BI /W 2 /H 2 /CS /G /BPC 8 ID \x40\x90\x90\x40 EI Q")
                continue
            size = 1 if style == "tiny" else 11
            colour = "1 1 1 rg" if style == "white" else "0 0 0 rg"
            mode = 3 if style == "invisible" else 0
            escaped = said.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream.append(f"BT /F1 {size} Tf {colour} {mode} Tr 60 {y} Td ({escaped}) Tj ET")
            y -= 24
        content = "\n".join(stream).encode("latin-1")
        objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(content), content))
        objects.append(
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 3 0 R>>>>/Contents %d 0 R>>"
            % len(objects)
        )
        kids.append(f"{len(objects)} 0 R")
    objects[0] = b"<</Type/Catalog/Pages 2 0 R>>"
    objects[1] = f"<</Type/Pages/Kids[{' '.join(kids)}]/Count {len(kids)}>>".encode()
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % at for at in offsets)
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def docx(*paragraphs: str, hidden: str = "") -> bytes:
    from docx import Document  # comes with the parser

    made = Document()
    for said in paragraphs:
        made.add_paragraph(said)
    if hidden:
        made.add_paragraph().add_run(hidden).font.hidden = True
    out = BytesIO()
    made.save(out)
    return out.getvalue()


def zip_bomb() -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"0" * (201 * 1024 * 1024))
    return out.getvalue()


def need_parser_models() -> None:
    folder = Path(os.environ.get("ASSAY_PARSER_MODELS", REPO_ROOT / ".data" / "parser-models"))
    if not (folder / "docling-project--docling-layout-heron").is_dir():
        pytest.skip(f"fetch the parser's models first: python -m assay_platform.parse.fetch {folder}")
