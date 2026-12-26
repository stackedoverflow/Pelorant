"""A whole Pelorant of its own: model layer, gateway, platform, worker and the site in front of them.

The programs are processes and only Caddy is a container, so a planted break needs a rebuild of
one program and nothing else. The database servers are the shared ones; the database, the bucket
and the vector collection are made here and removed here.

Only the model layer is stubbed: its own stub connection, which costs nothing.
"""

import asyncio
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

import httpx
from pelorant_platform.core.cli import create_platform_admin, migrate
from pelorant_platform.core.settings import REPO_ROOT, Settings
from pelorant_platform.files.store import ObjectStore
from pelorant_platform.store.vectors import collection_name
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

QDRANT = "http://127.0.0.1:56333"
DIMENSIONS = 64
CADDY = "caddy:2.11.9-alpine"
RERANK_IMAGE = "ghcr.io/huggingface/text-embeddings-inference:cpu-arm64-1.10.1"
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2-int8@233902d25c44"
ADMIN = {"email": "operator@isolation.example", "password": "a long test password, made up"}


def shared_dir() -> Path:
    """The main checkout: secrets and parser models live there, not in a worktree."""
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],  # noqa: S607
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return Path(common).parent / ".data"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
    return port


@dataclass
class Stack:
    url: str  # the public address, served by Caddy
    settings: Settings
    collection: str
    logs: Path
    bucket: str
    database: str


async def _sql(url: object, statement: str) -> None:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")  # type: ignore[arg-type]
    async with engine.connect() as conn:
        for part in statement.split(";\n"):
            if part.strip():
                await conn.execute(text(part))
    await engine.dispose()


def _wait(url: str, process: subprocess.Popen[bytes] | None, log: Path | None, seconds: float = 60) -> None:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if process is not None and process.poll() is not None:
            break
        try:
            if httpx.get(url, timeout=1).status_code < 500:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    tail = log.read_text()[-2000:] if log else ""
    raise RuntimeError(f"nothing answered at {url}\n{tail}")


def _caddyfile(gateway: int, platform: int) -> str:
    """The product's own site file, pointed at these processes, so its headers are tested too."""
    site = (REPO_ROOT / "web" / "Caddyfile").read_text()
    site = site.replace("platform:8000", f"host.docker.internal:{platform}")
    return site.replace("gateway:8080", f"host.docker.internal:{gateway}")


def _reranker(name: str, model: Path) -> str:
    """Start the reranker as compose does, and return its entry for the model layer's config."""
    subprocess.run(  # noqa: S603
        [  # noqa: S607
            "docker",
            "run",
            "-d",
            "--name",
            name,
            "--label",
            "pelorant.isolation",
            "-p",
            "127.0.0.1:0:80",
            "--cpuset-cpus",
            "0-3",
            "--memory",
            "512m",
            "-v",
            f"{model.resolve()}:/model:ro",
            RERANK_IMAGE,
            "--model-id",
            "/model",
            "--port",
            "80",
            "--max-client-batch-size",
            "200",
            "--max-batch-tokens",
            "2048",
            "--auto-truncate",
            "true",
        ],
        check=True,
        capture_output=True,
    )
    bound = subprocess.run(  # noqa: S603
        ["docker", "port", name, "80/tcp"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()[0]
    _wait(f"http://{bound}/health", None, None)
    return (
        f'[connections.local]\nprovider = "local"\nadapter = "tei_rerank"\nbase_url = "http://{bound}"\n'
        f'model = "{RERANK_MODEL}"\nfamily = "minilm"\nmax_input_tokens = 512\nhosted = false\npinned = true\nat_once = 1\n'
    )


def _spending(logs: Path) -> dict[str, str]:
    """Where the model layer counts money. A paid run must be told the project's own record:
    a new one here would start the lifetime limit again from nothing."""
    if "ISO_MODELS_CONFIG" in os.environ and os.environ.get("PELORANT_PAID_CALLS"):
        if not (kept := os.environ.get("PELORANT_SPEND_DIR")):
            raise RuntimeError("Set PELORANT_SPEND_DIR to the project's .spend folder before a paid run.")
        return {"PELORANT_SPEND_DIR": kept}
    return {"PELORANT_SPEND_DIR": str(logs), "PELORANT_SPEND_INIT": "yes"}


@contextmanager
def running(
    gateway_env: dict[str, str] | None = None, model_marks: str = "", rerank: bool = False
) -> Iterator[Stack]:
    """Start everything, and remove everything on the way out.

    ISO_BREAK_SQL names a file of SQL run after the migrations: how a planted break weakens row
    security without touching the contract. ISO_MODELS_CONFIG swaps the stub for real models.
    `rerank` adds the real local reranker, in a container of this run's own: what load needs.
    """
    tag = secrets.token_hex(4)
    database, bucket, model = f"iso_{tag}", f"iso-{tag}", f"iso-{tag}{model_marks}"
    shared = shared_dir()
    secrets_dir = Path(os.environ.get("PELORANT_SECRETS_DIR", shared / "secrets"))
    base = replace(Settings.from_env(), secrets_dir=secrets_dir)
    os.environ["PELORANT_SECRETS_DIR"] = str(secrets_dir)
    settings = replace(base, db_name=database, s3_bucket=bucket)
    server = replace(base, db_name="postgres").owner_url()
    logs = Path(tempfile.mkdtemp(prefix="iso-"))
    processes: list[subprocess.Popen[bytes]] = []
    container = f"isolation-{tag}-web"
    reranker = f"isolation-{tag}-rerank"
    collection = collection_name("stub", model, DIMENSIONS)
    store = ObjectStore(settings)

    def start(name: str, argv: list[str], env: dict[str, str]) -> subprocess.Popen[bytes]:
        with (logs / f"{name}.log").open("wb") as out:
            process = subprocess.Popen(  # noqa: S603 (our own programs)
                argv, env={"PATH": os.environ["PATH"]} | env, stdout=out, stderr=out, cwd=REPO_ROOT
            )
        processes.append(process)
        return process

    try:
        asyncio.run(_sql(server, f"CREATE DATABASE {database}"))
        migrate(settings.owner_url())
        if broken := os.environ.get("ISO_BREAK_SQL"):
            asyncio.run(_sql(settings.owner_url(), Path(broken).read_text()))
        asyncio.run(store.ensure_bucket())
        asyncio.run(
            create_platform_admin(settings.owner_url(), ADMIN["email"], "Operator", ADMIN["password"])
        )

        ranking = _reranker(reranker, shared / "rerank-model") if rerank else None
        config = os.environ.get("ISO_MODELS_CONFIG")
        if config is None:
            config = str(logs / "models.toml")
            Path(config).write_text(
                f'[jobs]\nanswer = "stub"\nembed = "stub"\nrerank = "{"local" if ranking else "stub"}"\n'
                "[spend]\nlifetime_limit = 0\n"
                "[budgets]\nother = 0\nembeddings = 0\neval = 0\n"
                '[connections.stub]\nprovider = "stub"\nadapter = "stub"\n'
                f'model = "{model}"\nfamily = "stub"\nhosted = false\npinned = true\n'
                'features = ["stream", "schema", "temperature", "reasoning", "batch"]\n'
                f"dimensions = {DIMENSIONS}\n" + (ranking or "")
            )
        ports = {name: free_port() for name in ("models", "gateway", "platform")}
        models_url = f"http://127.0.0.1:{ports['models']}"
        target = Path(os.environ.get("CARGO_TARGET_DIR", REPO_ROOT / "target")) / "debug"
        # A given config names its own keys, so whoever runs it gives the model layer their shell.
        real = dict(os.environ) if "ISO_MODELS_CONFIG" in os.environ else {}
        p = start(
            "models",
            [str(target / "pelorant-models")],
            {
                "MODELS_TOKEN": settings.secret("models_token"),
                "PELORANT_MODELS_CONFIG": config,
                "PELORANT_MODELS_ADDR": f"127.0.0.1:{ports['models']}",
            }
            | _spending(logs)
            | real,
        )
        _wait(f"{models_url}/healthz", p, logs / "models.log")

        platform_env = {
            # Without it an eval run asks whatever gateway is on the usual port.
            "PELORANT_GATEWAY_URL": f"http://127.0.0.1:{ports['gateway']}",
            "PELORANT_SECRETS_DIR": str(secrets_dir),
            "PELORANT_DB_NAME": database,
            "PELORANT_S3_BUCKET": bucket,
            "PELORANT_MODELS_URL": models_url,
            "PELORANT_QDRANT_URL": QDRANT,
            "PELORANT_PARSER_MODELS": str(shared / "parser-models"),
            "HOME": str(logs),
        }
        python = sys.executable
        p = start(
            "platform",
            [
                python,
                "-m",
                "uvicorn",
                "--factory",
                "pelorant_platform.core.app:create_app",
                "--host",
                "127.0.0.1",
                "--port",
                str(ports["platform"]),
            ],
            platform_env,
        )
        _wait(f"http://127.0.0.1:{ports['platform']}/health", p, logs / "platform.log")
        start(
            "worker",
            [
                python,
                "-c",
                "import sys; from pelorant_platform.core.cli import main; sys.exit(main(['work']))",
            ],
            platform_env,
        )

        def key(name: str) -> str:
            return str(secrets_dir / name)

        p = start(
            "gateway",
            [str(target / "pelorant-gateway")],
            {
                "PELORANT_GATEWAY_ADDR": f"127.0.0.1:{ports['gateway']}",
                "PELORANT_DATABASE_URL": f"postgres://pelorant_app@127.0.0.1:55432/{database}",
                "PELORANT_DATABASE_PASSWORD_FILE": key("postgres_app"),
                "PELORANT_QDRANT_URL": "http://127.0.0.1:56334",
                "PELORANT_QDRANT_KEY_FILE": key("qdrant_key"),
                "PELORANT_S3_URL": "http://127.0.0.1:58333",
                "PELORANT_S3_BUCKET": bucket,
                "PELORANT_S3_ACCESS_FILE": key("s3_access"),
                "PELORANT_S3_SECRET_FILE": key("s3_secret"),
                "PELORANT_OBJECT_MASTER_KEY_FILE": key("object_master_key"),
                "PELORANT_MODELS_URL": models_url,
                "MODELS_TOKEN_FILE": key("models_token"),
                "PELORANT_TOKEN_PUBLIC_KEY_FILE": key("token_public"),
                # The suite asks far faster than a person; the limits have their own tests.
                "PELORANT_USER_REQUESTS_PER_MINUTE": "1000000",
                "PELORANT_ORG_REQUESTS_PER_MINUTE": "1000000",
            }
            | (gateway_env or {}),
        )
        _wait(f"http://127.0.0.1:{ports['gateway']}/readyz", p, logs / "gateway.log")

        (logs / "Caddyfile").write_text(_caddyfile(ports["gateway"], ports["platform"]))
        site = REPO_ROOT / "web" / "dist"
        site.mkdir(exist_ok=True)
        subprocess.run(  # noqa: S603
            [  # noqa: S607
                "docker",
                "run",
                "-d",
                "--name",
                container,
                "--label",
                "pelorant.isolation",
                "-p",
                "127.0.0.1:0:8080",
                "-v",
                f"{logs / 'Caddyfile'}:/etc/caddy/Caddyfile:ro",
                "-v",
                f"{site}:/srv:ro",
                CADDY,
            ],
            check=True,
            capture_output=True,
        )
        bound = subprocess.run(  # noqa: S603
            ["docker", "port", container, "8080/tcp"],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()[0]
        url = f"http://{bound}"
        _wait(f"{url}/api/health", None, None)
        yield Stack(url, settings, collection, logs, bucket, database)
    finally:
        subprocess.run(["docker", "rm", "-f", container, reranker], capture_output=True, check=False)  # noqa: S603, S607
        for process in reversed(processes):
            process.terminate()
        for process in processes:
            try:
                process.wait(20)
            except subprocess.TimeoutExpired:
                process.kill()
        asyncio.run(_sql(server, f"DROP DATABASE IF EXISTS {database} WITH (FORCE)"))
        for page in store.client.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            for item in page.get("Contents", []):
                store.client.delete_object(Bucket=bucket, Key=item["Key"])
        store.client.delete_bucket(Bucket=bucket)
        # Plain HTTP: the vector store's client belongs to the two parts that search it.
        key = {"api-key": settings.secret("qdrant_key")}
        httpx.delete(f"{QDRANT}/collections/{collection}", headers=key, timeout=30).raise_for_status()
        if os.environ.get("ISO_KEEP_LOGS"):
            print(f"logs kept in {logs}")
        else:
            shutil.rmtree(logs, ignore_errors=True)
        print(
            json.dumps(
                {
                    "removed": {
                        "database": database,
                        "bucket": bucket,
                        "collection": collection,
                        "container": container,
                    }
                }
            )
        )
