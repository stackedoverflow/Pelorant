"""An organisation with test questions and two releases, ready for a run. Real gateway, stub models."""

import asyncio
import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid7

import yaml  # type: ignore[import-untyped]
from pelorant_platform.core.settings import REPO_ROOT
from pelorant_platform.files.store import ObjectStore
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.reads_stack import NAMESPACE, Organisation, Publisher, manifest

HR = REPO_ROOT / "fixtures" / "halden-rail" / "hr-policy"
PARSER = "fixture:1"


@dataclass
class EvalWorld:
    org: Organisation
    live: str
    candidate: str

    @property
    def base(self) -> str:
        return self.org.base


def hr_documents() -> list[dict[str, Any]]:
    """Each version of each HR document: its text as published, without the front matter."""
    found = []
    for path in sorted((HR / "docs").glob("*.md")):
        _, front, body = path.read_text(encoding="utf-8").split("---\n", 2)
        head = yaml.safe_load(front)
        found.append({**head, "text": body.strip() + "\n"})
    return found


def _sections(body: str) -> list[tuple[int, int]]:
    starts = [0, *(i + 1 for i in range(len(body)) if body.startswith("\n## ", i))]
    return [(a, b) for a, b in zip(starts, [*starts[1:], len(body)], strict=True) if body[a:b].strip()]


async def publish(
    publisher: Publisher, docs: Sequence[dict[str, Any]], *, live: dict[str, Any], candidate: dict[str, Any]
) -> EvalWorld:
    """Documents with parsed text, passages and vectors, and two releases over them."""
    org = await publisher.organisation()
    world, stack = publisher.world, publisher.stack
    tenant, org_id = org.tenant, org.tenant.org_id
    names = sorted({g for d in docs for g in d["access"]} | {"all-staff", "managers", "hr-team"})
    groups = {name: uuid7() for name in names}
    for name, group in groups.items():
        await world.sql(
            "INSERT INTO groups (org_id, group_id, name) VALUES (:o, :g, :n)", o=org_id, g=group, n=name
        )
        for role in ("org_admin", "domain_owner"):
            await world.sql(
                "INSERT INTO group_members (org_id, group_id, user_id) VALUES (:o, :g, :u)",
                o=org_id,
                g=group,
                u=tenant.users[role].user_id,
            )
    engine = create_async_engine(world.settings.owner_url(), poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            files = await ObjectStore(world.settings).for_org(conn, org_id)
    finally:
        await engine.dispose()
    ids: dict[str, UUID] = {}
    points = []
    versions: dict[str, list[dict[str, Any]]] = {}
    for doc in docs:
        versions.setdefault(doc["doc_id"], []).append(doc)
    for doc_id, found in versions.items():
        found.sort(key=lambda d: d["version"])
        ids[doc_id] = document_id = uuid7()
        readers = [groups[g] for g in found[0]["access"]]
        await world.sql(
            "INSERT INTO documents (org_id, document_id, domain_id, external_id, title, family, access_groups) "
            "VALUES (:o, :doc, :d, :e, :t, :e, :g)",
            o=org_id,
            doc=document_id,
            d=tenant.domain,
            e=doc_id,
            t=found[0]["title"],
            g=readers,
        )
        for n, doc in enumerate(found):
            body, version = doc["text"], str(doc["version"])
            digest = hashlib.sha256(body.encode()).hexdigest()
            starts: date = doc["effective_from"]
            ends = found[n + 1]["effective_from"] - timedelta(days=1) if n + 1 < len(found) else None
            await world.sql(
                "INSERT INTO document_versions (org_id, document_id, version, content_sha256, media_type, bytes, "
                "effective_from, effective_to) VALUES (:o, :doc, :v, :h, 'text/markdown', :n, :f, :t)",
                o=org_id,
                doc=document_id,
                v=version,
                h=digest,
                n=len(body.encode()),
                f=starts,
                t=ends,
            )
            await world.sql(
                "INSERT INTO parsed_versions (org_id, document_id, version, parser, text_ref, pages, words) "
                "VALUES (:o, :doc, :v, :p, :ref, 1, :w)",
                o=org_id,
                doc=document_id,
                v=version,
                p=PARSER,
                ref=await files.put("parsed", body.encode()),
                w=len(body.split()),
            )
            for ordinal, (start, end) in enumerate(_sections(body)):
                passage = body[start:end]
                chunk_id = hashlib.sha256(f"{document_id}:{version}:{ordinal}".encode()).hexdigest()[:32]
                await world.sql(
                    "INSERT INTO chunks (org_id, chunk_id, domain_id, document_id, version, parser, chunker, ordinal, "
                    "text, spans, page, tokens, content_sha256) VALUES (:o, :c, :d, :doc, :v, :p, 'fixture', :k, "
                    ":body, CAST(:spans AS jsonb), 1, :n, :h)",
                    o=org_id,
                    c=chunk_id,
                    d=tenant.domain,
                    doc=document_id,
                    v=version,
                    p=PARSER,
                    k=ordinal,
                    body=passage,
                    spans=json.dumps([{"start": start, "end": end}]),
                    n=len(passage.split()),
                    h=hashlib.sha256(passage.encode()).hexdigest(),
                )
                payload: dict[str, Any] = {
                    "tenant": f"{org_id}:{tenant.domain}",
                    "org_id": str(org_id),
                    "domain_id": str(tenant.domain),
                    "index_id": "ix",
                    "document_id": str(document_id),
                    "version": version,
                    "chunk_id": chunk_id,
                    "access": [str(g) for g in readers],
                    "effective_from": (starts - date(1970, 1, 1)).days,
                }
                if ends is not None:
                    payload["effective_to"] = (ends - date(1970, 1, 1)).days
                keyword = {
                    "text": passage,
                    "model": "qdrant/bm25",
                    "options": {"k": 1.2, "b": 0.75, "language": "english"},
                }
                vector = await asyncio.to_thread(stack.embed, passage)
                point = str(uuid.uuid5(NAMESPACE, f"ix:{chunk_id}"))
                points.append(
                    {"id": point, "vector": {"dense": vector, "keyword": keyword}, "payload": payload}
                )
    await asyncio.to_thread(stack.qdrant, "PUT", "/points?wait=true", {"points": points})
    releases = []
    for number, settings in ((2, live), (3, candidate)):
        made = manifest(**settings)
        releases.append(await publisher.release(org, number, made))
    await publisher.switch(org, releases[0])
    return EvalWorld(org, releases[0], releases[1])


async def import_questions(
    publisher: Publisher, made: EvalWorld, lines: str, set_name: str = "dev"
) -> dict[str, Any]:
    owner = await publisher.api.headers(made.org.user("domain_owner"))
    reply = await publisher.api.call(
        "POST", f"{made.base}/test-sets", owner, {"set": set_name, "name": "HR tuning set", "lines": lines}
    )
    assert reply.status_code == 200, reply.text
    result: dict[str, Any] = reply.json()
    return result


async def waiting_questions(
    publisher: Publisher, made: EvalWorld, role: str = "domain_owner", set_name: str = "dev"
) -> list[dict[str, Any]]:
    """What the person sees to decide on, a page at a time."""
    headers = await publisher.api.headers(made.org.user(role))
    found: list[dict[str, Any]] = []
    cursor = ""
    while True:
        reply = await publisher.api.call(
            "GET", f"{made.base}/test-sets/{set_name}/questions?state=waiting&limit=200{cursor}", headers
        )
        assert reply.status_code == 200, reply.text
        found += reply.json()["questions"]
        if not reply.json()["next_cursor"]:
            return found
        cursor = f"&cursor={reply.json()['next_cursor']}"


async def accept_each(
    publisher: Publisher, made: EvalWorld, role: str = "domain_owner", set_name: str = "dev", *, but: str = ""
) -> None:
    """A person reading the questions and accepting them, one request for each: there is no other way."""
    headers = await publisher.api.headers(made.org.user(role))
    for question in await waiting_questions(publisher, made, role, set_name):
        if question["question_id"] == but:
            continue
        reply = await publisher.api.call(
            "POST",
            f"{made.base}/test-sets/{set_name}/questions/{question['question_id']}/accept",
            headers,
            {"body_sha256": question["body_sha256"]},
        )
        assert reply.status_code == 200, reply.text
