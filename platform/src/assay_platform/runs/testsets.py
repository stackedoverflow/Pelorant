"""A domain's test questions: bringing them in, listing them, and freezing them for a run."""

import json
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any, Literal
from uuid import UUID

from assay_evals.metrics import parse_key
from assay_evals.run import Line, parse_line, set_version
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from assay_platform.core import audit
from assay_platform.core.context import RequestContext
from assay_platform.core.errors import Conflict, NotFound
from assay_platform.files.store import ObjectStore, OrgFiles
from assay_platform.ingest.db import lock_files

SetName = Literal["dev", "sealed", "regression", "adversarial"]
QuestionState = Literal["waiting", "accepted", "retired"]
_DECIDE = "testset.accept_question"
_READ_SEALED = "testset.read_sealed"
# Units that are written the same however many there are.
_UNCOUNTED = frozenset({"percent", "usd", "eur", "gbp", "inr", "jpy"})
# Kept with each question because the schema has no table of test sets. Not part of the version.
_NAME = "test_set_name"

# Why a run is incomplete when a person ended it. Such a run is not continued.
STOPPED = "Someone stopped the run."
# A purge removed the stored copy of the run's questions, or one of the questions.
QUOTES_DELETED = (
    "A document this run's test questions quote was deleted, so the run can't be continued. Start a new run."
)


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
    # A purge holds this while it removes questions, so none is written back after it looked.
    await lock_files(ctx.conn, ctx.org)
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
                "retired_by = NULL, retired_reason = NULL, "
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


# Accepting ----------------------------------------------------------------------


class Accept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Retire(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=500)


def body_sha256(body: Mapping[str, Any]) -> str:
    """The hash of one question as it stands: what a person saw when they accepted it."""
    return set_version([{k: v for k, v in body.items() if k != _NAME}])[0]


async def accepted_ids(
    ctx: RequestContext, domain_id: UUID, bodies: Sequence[Mapping[str, Any]]
) -> list[str]:
    """Which of these questions a person has accepted, as worded here."""
    asked = {b["question_id"]: body_sha256(b) for b in bodies}
    rows = await ctx.conn.execute(
        text(
            "SELECT question_id, body FROM test_questions "
            "WHERE org_id = :o AND domain_id = :d AND accepted_by IS NOT NULL"
        ),
        {"o": ctx.org, "d": domain_id},
    )
    return [r.question_id for r in rows if asked.get(r.question_id) == body_sha256(r.body)]


async def sealed_readers(ctx: RequestContext, domain_id: UUID) -> int:
    """How many people have read sealed questions of this domain before now."""
    count = await ctx.conn.execute(
        text(
            "SELECT count(DISTINCT actor_id) FROM audit_log "
            "WHERE org_id = :o AND action = :a AND object_id = :d"
        ),
        {"o": ctx.org, "a": _READ_SEALED, "d": str(domain_id)},
    )
    return int(count.scalar_one())


def expected(key: Mapping[str, Any]) -> str:
    """The answer key in words."""
    parsed = parse_key(key)
    match parsed.type:
        case "number":
            scale = "" if parsed.scale == "one" else f" {parsed.scale}"
            unit = parsed.unit or ""
            if unit and unit not in _UNCOUNTED and parsed.value != "1":
                unit += "s"
            return f"{parsed.value}{scale} {unit}".strip()
        case "date" | "id":
            return parsed.value
        case "choice":
            return parsed.value
        case "list":
            items = ", ".join(phrasings[0] for phrasings in parsed.items)
            return f"{items} (in this order)" if parsed.ordered else items
        case "refusal":
            return "Should be refused"
        case "text":
            return "; ".join(parsed.facts)


class _Questions:
    """A domain's questions, as far as this person may see them.

    A question is shown only to someone who can open every document its evidence is in: the
    question, its quote and the document's title all say what the document says.
    """

    def __init__(self, ctx: RequestContext, files: OrgFiles, domain_id: UUID, set_name: str) -> None:
        self.ctx, self.domain_id, self.set_name = ctx, domain_id, set_name
        self.evidence = _Evidence(ctx, files)
        self.documents: dict[str, tuple[UUID, str]] = {}
        self.open: set[UUID] = set()

    async def load(self) -> None:
        # Row security leaves out what this person can't open.
        rows = await self.ctx.conn.execute(
            text(
                "SELECT document_id, external_id, title FROM documents "
                "WHERE org_id = :o AND domain_id = :d AND deleted_at IS NULL"
            ),
            {"o": self.ctx.org, "d": self.domain_id},
        )
        for r in rows:
            self.open.add(r.document_id)
            self.documents[r.external_id] = (r.document_id, r.title)

    async def rows(self, question_id: str | None = None) -> list[Any]:
        # Ends one of two ways, both written here: every question in order, or one, locked.
        end = "ORDER BY q.question_id" if question_id is None else "AND q.question_id = :q FOR UPDATE OF q"
        found = await self.ctx.conn.execute(
            text(
                "SELECT q.question_id, q.body, q.documents, q.accepted_by, q.retired_at, q.retired_reason, "  # noqa: S608
                "coalesce(q.retired_at, q.accepted_at) AS decided_at, u.name AS decided_by "
                "FROM test_questions q LEFT JOIN users u ON u.org_id = q.org_id AND u.user_id = "
                "CASE WHEN q.retired_at IS NULL THEN q.accepted_by ELSE q.retired_by END "
                f"WHERE q.org_id = :o AND q.domain_id = :d AND q.set_name = :s {end}"
            ),
            {"o": self.ctx.org, "d": self.domain_id, "s": self.set_name, "q": question_id},
        )
        return list(found)

    def within_reach(self, row: Any) -> bool:  # noqa: ANN401
        return set(row.documents) <= self.open and all(
            e["doc_id"] in self.documents for e in row.body["evidence"]
        )

    async def one(self, question_id: str) -> Any:  # noqa: ANN401
        """The row, locked. Out of reach reads the same as not there."""
        rows = await self.rows(question_id)
        if not rows or not self.within_reach(rows[0]):
            raise NotFound
        return rows[0]

    async def view(self, row: Any) -> dict[str, Any]:  # noqa: ANN401
        """`TestQuestion` of api.d.ts."""
        body = row.body
        evidence = []
        for e in body["evidence"]:
            document_id, title = self.documents[e["doc_id"]]
            version = str(e["version"])
            evidence.append(
                {
                    "document_id": str(document_id),
                    "title": title,
                    "version": version,
                    "quote": e["quote"],
                    "found": await self.evidence.found(document_id, version, e["quote"]),
                }
            )
        return {
            "question_id": row.question_id,
            "body_sha256": body_sha256(body),
            "text": body["text"],
            "type": body["type"],
            "origin": body["origin"],
            "as_of": body["as_of"],
            "asker_groups": body["asker_groups"],
            "expected": expected(body["key"]),
            "evidence": evidence,
            "state": _state(row),
            "decided_by": row.decided_by,
            "decided_at": row.decided_at and row.decided_at.isoformat(),
            "reason": row.retired_reason,
        }

    async def read(self, shown: int) -> None:
        if self.set_name == "sealed" and shown:
            await audit.record(
                self.ctx.conn,
                org_id=self.ctx.org,
                actor_id=self.ctx.user_id,
                action=_READ_SEALED,
                object_kind="domain",
                object_id=str(self.domain_id),
                detail={"questions": shown},
            )


def _state(row: Any) -> QuestionState:  # noqa: ANN401
    if row.retired_at is not None:
        return "retired"
    return "accepted" if row.accepted_by is not None else "waiting"


async def _questions(ctx: RequestContext, store: ObjectStore, domain_id: UUID, set_name: str) -> _Questions:
    await ctx.require_domain(_DECIDE, domain_id)
    found = _Questions(ctx, await store.for_org(ctx.conn, ctx.org), domain_id, set_name)
    await found.load()
    return found


async def list_questions(
    ctx: RequestContext,
    store: ObjectStore,
    domain_id: UUID,
    set_name: SetName,
    state: QuestionState | None,
    group: str | None,
    cursor: str | None,
    limit: int,
) -> dict[str, Any]:
    """`TestQuestions` of api.d.ts. The counts are of the whole set, whatever is filtered."""
    questions = await _questions(ctx, store, domain_id, set_name)
    rows = await questions.rows()
    reachable = [r for r in rows if questions.within_reach(r)]
    matching = sorted(
        (
            r
            for r in reachable
            if (state is None or _state(r) == state)
            and (group is None or r.body["type"] == group)
            and (cursor is None or r.question_id > cursor)
        ),
        key=lambda r: r.question_id,
    )
    page = matching[:limit]
    shown = [await questions.view(r) for r in page]
    await questions.read(len(shown))
    counts = Counter(_state(r) for r in reachable)
    return {
        "questions": shown,
        "next_cursor": page[-1].question_id if len(matching) > limit else None,
        **{s: counts[s] for s in ("waiting", "accepted", "retired")},
        "out_of_reach": len(rows) - len(reachable),
    }


async def _decided(
    questions: _Questions, question_id: str, action: str, detail: dict[str, str | int | bool | None]
) -> dict[str, Any]:
    ctx = questions.ctx
    await audit.record(
        ctx.conn,
        org_id=ctx.org,
        actor_id=ctx.user_id,
        action=action,
        object_kind="test_question",
        object_id=question_id,
        detail=detail,
    )
    await questions.read(1)
    return await questions.view(await questions.one(question_id))


async def accept(
    ctx: RequestContext,
    store: ObjectStore,
    domain_id: UUID,
    set_name: SetName,
    question_id: str,
    body: Accept,
) -> dict[str, Any]:
    """One question, and only as it was on the person's screen."""
    questions = await _questions(ctx, store, domain_id, set_name)
    row = await questions.one(question_id)
    if row.retired_at is not None or body_sha256(row.body) != body.body_sha256:
        raise Conflict(
            "This question changed while you were reading it. Read it again, then decide.",
            code="question_changed",
        )
    await ctx.conn.execute(
        text(
            "UPDATE test_questions SET accepted_by = :u, accepted_at = now() "
            "WHERE org_id = :o AND domain_id = :d AND question_id = :q AND accepted_by IS NULL"
        ),
        {"o": ctx.org, "d": domain_id, "q": question_id, "u": ctx.user_id},
    )
    detail: dict[str, str | int | bool | None] = {"set": set_name, "body_sha256": body.body_sha256}
    return await _decided(questions, question_id, "testset.accept_question", detail)


async def retire(
    ctx: RequestContext,
    store: ObjectStore,
    domain_id: UUID,
    set_name: SetName,
    question_id: str,
    body: Retire,
) -> dict[str, Any]:
    """Take a question out of the live set, which makes a new version of it."""
    questions = await _questions(ctx, store, domain_id, set_name)
    await questions.one(question_id)
    await ctx.conn.execute(
        text(
            "UPDATE test_questions SET retired_at = now(), retired_by = :u, retired_reason = :why "
            "WHERE org_id = :o AND domain_id = :d AND question_id = :q AND retired_at IS NULL"
        ),
        {"o": ctx.org, "d": domain_id, "q": question_id, "u": ctx.user_id, "why": body.reason},
    )
    # The reason is a person's own words, so it stays with the question and out of the audit log.
    return await _decided(questions, question_id, "testset.retire_question", {"set": set_name})
