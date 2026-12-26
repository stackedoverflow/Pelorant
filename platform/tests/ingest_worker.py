"""`pelorant-platform work` as its own process, for tests that kill it.

It runs the real command with two additions: the queue method core/jobs.py lacks, and, when
PELORANT_TEST_CRASH names a point, a `kill -9` of itself on reaching it.
"""

import hashlib
import os
import signal
import sys
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pelorant_platform.core.db import Database
from pelorant_platform.core.jobs import JobWorker
from pelorant_platform.files.store import OrgFiles
from pelorant_platform.ingest import parsing, work
from pelorant_platform.ingest.models import ModelLayer
from pelorant_platform.releases import build
from pelorant_platform.store.vectors import Vectors

LEASE = timedelta(seconds=2)


def die() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def always(*_: Any, **__: Any) -> bool:
    return True


def around(
    owner: Any,
    name: str,
    *,
    before: Callable[..., bool] | None = None,
    after: Callable[..., bool] | None = None,
) -> None:
    real: Callable[..., Awaitable[Any]] = getattr(owner, name)

    async def patched(*args: Any, **kwargs: Any) -> Any:
        if before and before(*args, **kwargs):
            die()
        result = await real(*args, **kwargs)
        if after and after(*args, **kwargs):
            die()
        return result

    setattr(owner, name, patched)


def crash_at(point: str) -> None:
    calls = [0]

    def second(*_: Any, **__: Any) -> bool:
        calls[0] += 1
        return calls[0] == 2

    def kind(wanted: str) -> Callable[..., bool]:
        return lambda _queue, job: job.kind == wanted

    if point == "parse:parsed":  # parsed, nothing written
        around(parsing, "parse", after=always)
    elif point == "parse:files":  # files stored, rows not committed
        around(parsing, "store_chunks", before=always)
    elif point == "parse:committed":
        around(JobWorker, "complete", before=kind("document.parse"))
    elif point == "index:before-embed":
        around(ModelLayer, "embed", before=always)
    elif point == "index:vectors-saved":  # paid for and stored, not yet in Qdrant
        around(Vectors, "upsert", before=always)
    elif point == "index:upserted":
        around(Vectors, "upsert", after=always)
    elif point == "index:second-batch":
        build.BATCH = 1
        around(ModelLayer, "embed", before=second)
    elif point == "index:built":
        around(JobWorker, "complete", before=kind("index.build"))
    elif point == "store:keeps-trace-texts":  # not a crash: the store says yes and keeps the file
        real = OrgFiles.delete

        async def keep(files: OrgFiles, key: str) -> None:
            if key.split("/")[2] not in ("prompt", "artifact"):
                await real(files, key)

        OrgFiles.delete = keep  # type: ignore[method-assign,assignment]
    elif point.startswith("purge:"):
        stage = point.removeprefix("purge:")
        if stage == "done":
            around(JobWorker, "complete", before=kind("document.purge"))
        elif stage == "vectors-deleted":
            around(Vectors, "delete_document", after=always)
        elif stage == "copies-deleted":  # the copies are gone, the questions not yet
            removing = [False]

            def reached(_run: object, _done: int, _total: int, at: str) -> bool:
                removing[0] = at == "tests"
                return False

            around(work.Run, "progress", before=reached)
            around(OrgFiles, "delete", after=lambda *_: removing[0])
        else:  # reaching a stage means every earlier one has finished
            around(work.Run, "progress", before=lambda _run, _done, _total, at: at == stage)
    else:
        raise ValueError(point)


def main() -> int:
    if sent := os.environ.get("PELORANT_TEST_EMBED_LOG"):

        def record(_layer: ModelLayer, texts: list[str], **_: Any) -> bool:
            with Path(sent).open("a") as out:
                out.writelines(hashlib.sha256(t.encode()).hexdigest() + "\n" for t in texts)
            return False

        around(ModelLayer, "embed", before=record)
    if point := os.environ.get("PELORANT_TEST_CRASH"):
        crash_at(point)  # after the recorder, so a crash "before embed" records nothing

    def queue(db: Database) -> JobWorker:
        return JobWorker(
            db, lease=LEASE, backoff=timedelta(seconds=60)
        )  # a failure shows, and is not retried

    if os.environ.get("PELORANT_TEST_ONCE"):
        real = work.work

        async def until_idle(services: work.Services) -> None:
            await real(services, once=True)

        work.work = until_idle  # type: ignore[assignment]
    return work.main(queue)


if __name__ == "__main__":
    raise SystemExit(main())
