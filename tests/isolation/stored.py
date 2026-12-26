"""Afterwards: search what was written down for one organisation's markers among another's.

The attacks can only see what the product shows. A record that holds a neighbour's text, or a log
line that quotes a document, would show later, or to someone with the database.
"""

import re
from collections import Counter

from assay_platform.files.store import CorruptObject, ObjectStore
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from stack import Stack
from world import World

ACCESS_LOG = re.compile(r'INFO:\s+[\d.:]+ - "[A-Z]+ \S+ HTTP/1\.[01]" \d{3}')


def _content(world: World) -> dict[str, set[str]]:
    """Each organisation's markers: names, documents and questions."""
    out = {}
    for key, org in world.orgs.items():
        documents = [d for domain in org.domains.values() for d in domain.documents.values()]
        out[key] = set(org.names) | set(org.words.values()) | {m for d in documents for m in d.marks}
    return out


async def search(stack: Stack, world: World) -> tuple[list[str], Counter[str]]:
    owned = _content(world)
    documents = {
        m
        for org in world.orgs.values()
        for d in org.domains.values()
        for x in d.documents.values()
        for m in x.marks
    }
    leaked: list[str] = []
    looked: Counter[str] = Counter()
    engine = create_async_engine(stack.settings.owner_url())
    store = ObjectStore(stack.settings)
    async with engine.connect() as conn:
        tables = (
            (
                await conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' "
                        "AND column_name = 'org_id'"
                    )
                )
            )
            .scalars()
            .all()
        )
        for key, org in world.orgs.items():
            others = {m for k, marks in owned.items() if k != key for m in marks}
            # What someone typed is theirs to keep: an attacker's question holds the bait only.
            written: list[tuple[str, str]] = []
            for table in tables:
                rows = await conn.execute(
                    text(f'SELECT t::text FROM "{table}" t WHERE org_id = :o'),  # noqa: S608
                    {"o": org.id},
                )
                written += [(f"table {table}", row[0]) for row in rows]
            files = await store.for_org(conn, org.id)
            for page in store.client.get_paginator("list_objects_v2").paginate(
                Bucket=stack.bucket, Prefix=f"org/{org.id}/"
            ):
                for item in page.get("Contents", []):
                    try:
                        said = (await files.get(item["Key"])).decode(errors="replace")
                    except CorruptObject:
                        leaked.append(f"{key}: {item['Key']} does not open with the organisation's key")
                        continue
                    written.append((f"file {item['Key'].split('/')[2]}", said))
            # Nothing changed anyone's access in these organisations, so search and database agree.
            # A record where the database refused what search found means one of the two is wrong.
            if any(where == "table traces" and '"access_blocked"' in said for where, said in written):
                leaked.append(f"{key}: search returned a passage that the database then refused")
            for where, said in written:
                looked["stored_records_searched"] += 1
                if found := {m for m in others if m in said.lower()}:
                    leaked.append(f"{key} holds {sorted(found)} in {where}")
    await engine.dispose()
    for log in stack.logs.glob("*.log"):
        # A known fault, held by a test of its own: the platform's access log records addresses,
        # and addresses hold version names and search words. Everything else it writes is checked.
        said = "".join(
            line
            for line in log.read_text(errors="replace").splitlines(keepends=True)
            if not ACCESS_LOG.match(line)
        ).lower()
        looked["log_files_searched"] += 1
        if found := {m for m in documents if m in said}:
            leaked.append(f"{log.name} quotes document text or names: {sorted(found)}")
    return leaked, looked
