"""The parse job: every version of one document that has no parsed text yet."""

import json

from pelorant_platform.core.errors import NotFound
from pelorant_platform.parse.run import ParseFailed, parse
from pelorant_platform.parse.text import PARSER, PLAIN, problem

from .chunk import MAX_TOKENS, chunk, chunker_id, uncovered
from .db import ALIVE, lock_domain, lock_files, one, run, store_chunks
from .work import JobFailed, Run

_INSERT = (
    "INSERT INTO parsed_versions (org_id, document_id, version, parser, text_ref, pages, words, problems, "
    "layout_ref) VALUES (:o, :d, :v, :p, :t, :pages, :words, CAST(:problems AS jsonb), :layout) "
    "ON CONFLICT DO NOTHING"
)


async def parse_document(job: Run) -> None:
    document_id = job.uuid("document_id")
    async with job.session() as conn:
        document = await one(
            conn,
            "SELECT title FROM documents WHERE document_id = :d AND domain_id = :dm",
            d=document_id,
            dm=job.tenant.domain_id,
        )
        if document is None:
            return
        pending = await run(
            conn,
            "SELECT v.version, v.content_sha256, v.media_type FROM document_versions v WHERE v.document_id = :d "  # noqa: S608
            f"AND {ALIVE} AND NOT EXISTS (SELECT 1 FROM parsed_versions p WHERE p.org_id = v.org_id "
            "AND p.document_id = v.document_id AND p.version = v.version AND p.parser = :p) ORDER BY v.created_at",
            d=document_id,
            p=PARSER,
        )
    failed = None
    for n, version in enumerate(pending):
        await job.progress(n, len(pending), "parse")
        key = f"org/{job.tenant.org_id}/original/{version.content_sha256}"
        try:
            result = await parse(version.media_type, await job.files.get(key))
        except ParseFailed as error:
            failed = error.code
            continue
        except NotFound:
            failed = "original_missing"
            continue
        chunks = chunk(result["text"], result["blocks"], document.title)
        problems = result["problems"]
        if lost := uncovered(result["text"], [(c.start, c.end) for c in chunks]):
            problems.append(
                problem("text_lost_in_chunks", f"{lost} characters are in no passage. Releases are blocked.")
            )
        layout = {k: result[k] for k in ("blocks", "pages", "checks")}
        async with job.session() as conn:
            await lock_domain(conn, job.tenant.org_id, job.tenant.domain_id)
            gone = await one(
                conn,
                f"SELECT 1 FROM document_versions v WHERE v.document_id = :d AND v.version = :v AND NOT ({ALIVE})",  # noqa: S608
                d=document_id,
                v=version.version,
            )
            if gone:
                continue
            await lock_files(conn, job.tenant.org_id)
            refs = {
                "layout": await job.files.put("parsed", json.dumps(layout).encode()),
                PARSER: await job.files.put("parsed", result["text"].encode()),
                PLAIN: await job.files.put("parsed", result["plain"].encode()),
            }
            common = {
                "o": job.tenant.org_id,
                "d": document_id,
                "v": version.version,
                "pages": len(result["pages"]),
            }
            await run(
                conn,
                _INSERT,
                **common,
                p=PARSER,
                t=refs[PARSER],
                words=result["words"],
                problems=json.dumps(problems),
                layout=refs["layout"],
            )
            await run(
                conn,
                _INSERT,
                **common,
                p=PLAIN,
                t=refs[PLAIN],
                words=result["plain_words"],
                problems="[]",
                layout=None,
            )
            await store_chunks(
                conn,
                job.tenant.org_id,
                job.tenant.domain_id,
                document_id,
                version.version,
                PARSER,
                chunker_id(MAX_TOKENS),
                chunks,
            )
    await job.progress(len(pending), len(pending), "parse")
    if failed:
        raise JobFailed(failed)
