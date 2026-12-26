"""What every read shares: who may look, the organisation's files, and references to releases."""

import asyncio
import logging
from functools import cache
from uuid import UUID

from sqlalchemy import text

from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import NotFound
from pelorant_platform.core.permissions import Level, authorize
from pelorant_platform.core.settings import Settings
from pelorant_platform.files.store import CorruptObject, Kind, ObjectStore, OrgFiles

from .shapes import ReleaseRef

log = logging.getLogger("pelorant.platform")
_AT_ONCE = 16
KINDS = ("live", "shadow", "eval", "replay", "experiment")


async def answer_reader(ctx: RequestContext, domain_id: UUID) -> Level:
    """May the caller read answers of this domain at all? Which rows, row security decides.

    A domain the caller can't see is not found; one whose content they can't see is refused.
    """
    await ctx.require_domain("domain.read", domain_id)
    action = "trace.read_all"
    if authorize(ctx.subject, action, domain_id) is Level.NO:
        action = "trace.read_own"
    return await ctx.require(action, domain_id)


@cache
def _store(settings: Settings) -> ObjectStore:
    # Building the storage client costs tens of milliseconds, so there is one per process.
    return ObjectStore(settings)


class Texts:
    """One organisation's stored texts. A text that is gone or damaged reads as None."""

    def __init__(self, files: OrgFiles) -> None:
        self._files = files
        self._slots = asyncio.Semaphore(_AT_ONCE)

    @classmethod
    async def of(cls, ctx: RequestContext, settings: Settings) -> Texts:
        return cls(await _store(settings).for_org(ctx.conn, ctx.org))

    async def read(self, kind: Kind, reference: str | None) -> str | None:
        if not reference:
            return None
        key = f"org/{self._files.org_id}/{kind}/{reference}"
        try:
            async with self._slots:
                return (await self._files.get(key)).decode()
        except NotFound:
            return None
        except (CorruptObject, UnicodeDecodeError) as error:
            log.error("a stored text can't be read: %s %s", key, type(error).__name__)
            return None


async def release_numbers(ctx: RequestContext, domain_id: UUID) -> dict[str, int]:
    rows = await ctx.conn.execute(
        text("SELECT release_id, number FROM releases WHERE org_id = :o AND domain_id = :d"),
        {"o": ctx.org, "d": domain_id},
    )
    return {r.release_id: r.number for r in rows}


def release_ref(numbers: dict[str, int], release_id: str | None) -> ReleaseRef | None:
    if release_id is None or release_id not in numbers:
        return None
    return ReleaseRef(release_id=release_id, number=numbers[release_id])


# Whether every document a test question draws on is one the reader may open. Row security on
# `documents` answers for the reader, so a question never reveals what its sources would not.
QUESTION_IS_READABLE = (
    "NOT EXISTS (SELECT 1 FROM unnest(q.documents) x WHERE NOT EXISTS "
    "(SELECT 1 FROM documents d WHERE d.org_id = q.org_id AND d.document_id = x))"
)
