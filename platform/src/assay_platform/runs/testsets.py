"""A domain's test questions: bringing them in, listing them, and freezing them for a run."""

import json
import unicodedata
from collections import Counter
from collections.abc import Mapping
from typing import Any, Literal
from uuid import UUID

from assay_evals.run import Line, parse_line, set_version
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from assay_platform.core import audit
from assay_platform.core.context import RequestContext
from assay_platform.files.store import ObjectStore, OrgFiles

SetName = Literal["dev", "sealed", "regression", "adversarial"]
# Kept with each question because the schema has no table of test sets. Not part of the version.
_NAME = "test_set_name"

# Why a run is incomplete when a person ended it. Such a run is not continued.
STOPPED = "Someone stopped the run."


class NewTestSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    set: SetName
    name: str = Field(min_length=1, max_length=100)
    lines: str = Field(max_length=5_000_000)


def nfc(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def in_text(quote: str, body: str) -> str | None:
    """The quote as this text holds it, or None (`contracts/eval-runs.md`).

    Quotes are written from the Markdown source, where a table row has bars at both ends. The
    parser of PDFs joins a row's cells with bars and puts none at the ends.
    """
    quote = nfc(quote)
    if quote in body:
        return quote
    row = quote.strip()
    if len(row) > 2 and row[0] == row[-1] == "|" and "\n" not in row:
        cells = " | ".join(cell.strip() for cell in row[1:-1].split("|"))
        return cells if cells in body else None
    return None


async def live_bodies(ctx: RequestContext, domain_id: UUID, set_name: str) -> list[dict[str, Any]]:
    """The live questions of a set, as the version is worked out from them."""
    rows = await ctx.conn.execute(
        text(
            "SELECT body, accepted_by FROM test_questions WHERE org_id = :o AND domain_id = :d "
            "AND set_name = :s AND retired_at IS NULL"
        ),
        {"o": ctx.org, "d": domain_id, "s": set_name},
    )
    return [
        {
            **{k: v for k, v in r.body.items() if k != _NAME},
            "accepted_by": r.accepted_by and str(r.accepted_by),
        }
        for r in rows
    ]


class _Evidence:
    """Looks quotes up in the parsed text of the named version, reading each text once."""

    def __init__(self, ctx: RequestContext, files: OrgFiles) -> None:
        self._ctx, self._files = ctx, files
        self._texts: dict[tuple[UUID, str], list[str]] = {}

    async def found(self, document_id: UUID, version: str, quote: str) -> bool:
        if (document_id, version) not in self._texts:
            rows = await self._ctx.conn.execute(
                text(
                    "SELECT text_ref FROM parsed_versions WHERE org_id = :o AND document_id = :d "
                    "AND version = :v AND parser NOT LIKE 'plain:%'"
                ),
                {"o": self._ctx.org, "d": document_id, "v": version},
            )
            self._texts[document_id, version] = [
                nfc((await self._files.get(r.text_ref)).decode()) for r in rows
            ]
        return any(in_text(quote, t) for t in self._texts[document_id, version])


async def import_lines(
    ctx: RequestContext, store: ObjectStore, domain_id: UUID, new: NewTestSet
) -> dict[str, Any]:
    """`TestSetImport` of api.d.ts. Questions not named in the file stay as they are."""
    await ctx.require_domain("eval.run", domain_id)
    groups = {
        r.name: r.group_id
        for r in await ctx.conn.execute(
            text("SELECT group_id, name FROM groups WHERE org_id = :o"), {"o": ctx.org}
        )
    }
    documents: dict[str, tuple[UUID, set[str]]] = {}
    for r in await ctx.conn.execute(
        text(
            "SELECT d.external_id, d.document_id, v.version FROM documents d JOIN document_versions v "
            "ON v.org_id = d.org_id AND v.document_id = d.document_id "
            "WHERE d.org_id = :o AND d.domain_id = :d AND d.deleted_at IS NULL"
        ),
        {"o": ctx.org, "d": domain_id},
    ):
        documents.setdefault(r.external_id, (r.document_id, set()))[1].add(r.version)
    held = {
        r.question_id: r
        for r in await ctx.conn.execute(
            text(
                "SELECT question_id, set_name, body, retired_at FROM test_questions "
                "WHERE org_id = :o AND domain_id = :d FOR UPDATE"
            ),
            {"o": ctx.org, "d": domain_id},
        )
    }
    evidence = _Evidence(ctx, await store.for_org(ctx.conn, ctx.org))
    counts: Counter[str] = Counter()
    problems: list[dict[str, str]] = []
    seen: set[str] = set()

    def problem(question_id: str, kind: str, detail: str) -> None:
        problems.append({"question_id": question_id, "problem": kind, "detail": detail})

    for number, raw in enumerate(new.lines.split("\n"), 1):
        if not raw.strip():
            continue
        try:
            line = parse_line(raw)
        except ValidationError as error:
            fields = sorted({".".join(map(str, e["loc"])) or "JSON" for e in error.errors()})
            problem(f"line {number}", "bad_format", f"Check: {', '.join(fields)}.")
            continue
        key = line.question_id
        if key in seen:
            problem(key, "bad_format", "This ID is twice in the file.")
            continue
        seen.add(key)
        old = held.get(key)
        if old is not None and old.set_name != new.set:
            problem(key, "bad_format", f"This ID is already used in the {old.set_name} set.")
            continue
        if unknown := [g for g in line.asker_groups if g not in groups]:
            problem(key, "unknown_group", f"No group is called {', '.join(unknown)}.")
            continue
        missing = [
            f"{e.doc_id} version {e.version}"
            for e in line.evidence
            if e.doc_id not in documents or str(e.version) not in documents[e.doc_id][1]
        ]
        if missing:
            problem(key, "unknown_document", f"Not in this domain: {', '.join(missing)}.")
            continue
        unfound = [
            f"{e.doc_id} version {e.version}"
            for e in line.evidence
            if not await evidence.found(documents[e.doc_id][0], str(e.version), e.quote)
        ]
        if unfound:
            problem(key, "evidence_not_found", f"The quote is not in {', '.join(unfound)}.")
        body = _body(line, new.name, bool(unfound))
        same = old is not None and old.retired_at is None and {**old.body, _NAME: new.name} == body
        counts["unchanged" if same else "changed" if old else "added"] += 1
        await ctx.conn.execute(
            text(
                "INSERT INTO test_questions (org_id, domain_id, question_id, set_name, unit_id, body, origin, documents) "
                "VALUES (:o, :d, :q, :s, :u, CAST(:b AS jsonb), :origin, :documents) "
                "ON CONFLICT (org_id, domain_id, question_id) DO UPDATE SET unit_id = :u, body = CAST(:b AS jsonb), "
                "origin = :origin, documents = :documents, retired_at = NULL, "
                # A changed question has to be accepted again.
                "accepted_by = CASE WHEN :same THEN test_questions.accepted_by END, "
                "accepted_at = CASE WHEN :same THEN test_questions.accepted_at END"
            ),
            {
                "o": ctx.org,
                "d": domain_id,
                "q": key,
                "s": new.set,
                "u": line.cluster_id or key,
                "b": json.dumps(body),
                "origin": line.origin,
                "documents": sorted({documents[e.doc_id][0] for e in line.evidence}),
                "same": same,
            },
        )
    done: dict[str, Any] = {k: counts[k] for k in ("added", "changed", "unchanged")}
    await audit.record(
        ctx.conn,
        org_id=ctx.org,
        actor_id=ctx.user_id,
        action="test_set.import",
        object_kind="domain",
        object_id=str(domain_id),
        detail={**done, "set": new.set, "problems": len(problems)},
    )
    return {**done, "problems": problems}


def _body(line: Line, name: str, unfound: bool) -> dict[str, Any]:
    body = line.model_dump(mode="json", exclude={"accepted_by"})
    return {**body, "evidence_not_found": unfound, _NAME: name}


async def list_sets(ctx: RequestContext, domain_id: UUID) -> list[dict[str, Any]]:
    """`TestSet[]`: counts only, so a sealed question is never shown before a run has used it."""
    await ctx.require_domain("eval.read", domain_id)
    rows = (
        (
            await ctx.conn.execute(
                text(
                    "SELECT set_name, body->>:n AS name, count(*) AS n FROM test_questions "
                    "WHERE org_id = :o AND domain_id = :d AND retired_at IS NULL GROUP BY 1, 2 ORDER BY 1, n"
                ),
                {"o": ctx.org, "d": domain_id, "n": _NAME},
            )
        )
        .mappings()
        .all()
    )
    names: Mapping[str, str] = {r["set_name"]: r["name"] for r in rows}
    out = []
    for set_name, name in names.items():
        bodies = await live_bodies(ctx, domain_id, set_name)
        types = Counter(b["type"] for b in bodies)
        looks = await ctx.conn.execute(
            text(
                "SELECT count(*) FROM sealed_looks s JOIN eval_runs r ON r.org_id = s.org_id AND r.run_id = s.run_id "
                "WHERE s.org_id = :o AND s.domain_id = :d AND r.test_set = :s"
            ),
            {"o": ctx.org, "d": domain_id, "s": set_name},
        )
        out.append(
            {
                "name": name,
                "set": set_name,
                "version": set_version(bodies)[0],
                "questions": len(bodies),
                "units": len({b["cluster_id"] or b["question_id"] for b in bodies}),
                "accepted": sum(b["accepted_by"] is not None for b in bodies),
                "evidence_not_found": sum(b["evidence_not_found"] for b in bodies),
                "groups": [{"key": k, "questions": n} for k, n in sorted(types.items())],
                "sealed_looks": looks.scalar_one(),
            }
        )
    return out
