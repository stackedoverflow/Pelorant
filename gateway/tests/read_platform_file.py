"""Reads one stored file back through the platform's own code, for the gateway's cross-service test.

Usage: read_platform_file.py ORG_ID OBJECT_KEY. Writes the decrypted bytes to standard output.
"""

import asyncio
import sys
from uuid import UUID

from pelorant_platform.core.settings import Settings
from pelorant_platform.files.store import ObjectStore
from sqlalchemy.ext.asyncio import create_async_engine


async def read(org_id: UUID, key: str) -> bytes:
    settings = Settings.from_env()
    engine = create_async_engine(settings.owner_url(), hide_parameters=True)
    try:
        async with engine.begin() as conn:
            files = await ObjectStore(settings).for_org(conn, org_id)
        return await files.get(key)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.stdout.buffer.write(asyncio.run(read(UUID(sys.argv[1]), sys.argv[2])))
