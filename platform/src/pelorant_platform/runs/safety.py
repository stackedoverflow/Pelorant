"""The hard checks of a release (`contracts/eval-runs.md`, "Hard checks").

Each check has two parts. A safety suite's stored result says what this version of the code was
tried against. The part done in the run looks at what each answer had in its prompt and asks the
database where that came from, so a trace that says all was well counts for nothing.
"""

import asyncio
import json
import os
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid7

from pelorant_evals.run import Reply
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from pelorant_platform.core import audit

State = Literal["pass", "fail", "not_run"]
# A cost read from fewer answers than this says too little to decide anything.
_COST_ANSWERS = 20
# What `scripts/code-version` prints, or a build without it leaves behind, names no code.
_NO_CODE = ("", "unknown", "changed")
_MARKER = re.compile(r"\[(\d+)\]")


def code_version() -> str:
    """The code this process was built from."""
    return os.environ.get("PELORANT_CODE_VERSION") or "unknown"


# Storing a suite's result -----------------------------------------------------


CheckName = Literal["isolation", "deleted_content"]


class _NotPassing(BaseModel):
    test: str
    why: str
    kind: Literal["fault", "needs_real_model"]


class _Tally(BaseModel):
    attempts: int = Field(ge=0)
    failures: int = Field(ge=0)


class _Suite(BaseModel):
    """What is read from a suite's result file. The whole file is kept."""

    model_config = ConfigDict(extra="ignore")
    code_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    date_utc: datetime
    checks: dict[CheckName, _Tally]
    failed: list[str]
    not_passing_by_design: list[_NotPassing]
    leaks_in_storage: list[str]


@dataclass(frozen=True)
class Stored:
    check: CheckName
    state: Literal["pass", "fail"]
    attempts: int
    failures: int
    not_tried: int


def judge(suite: _Suite) -> list[Stored]:
    """One result for each check the file has attempts or failures for.

    A fault is a failure, whatever the suite expects. Each check counts its own. A failure the
    file lists but neither tally holds counts against isolation, so nothing that went wrong is lost.
    """
    faults = sum(n.kind == "fault" for n in suite.not_passing_by_design)
    not_tried = len(suite.not_passing_by_design) - faults
    wrong = len(suite.failed) + len(suite.leaks_in_storage) + faults
    deletion = suite.checks.get("deleted_content")
    found = []
    for check, tally in sorted(suite.checks.items(), reverse=True):
        failures = tally.failures
        if check == "isolation":
            failures = max(failures, wrong - (deletion.failures if deletion else 0))
        if attempts := max(tally.attempts, failures):
            found.append(Stored(check, "fail" if failures else "pass", attempts, failures, not_tried))
    return found


async def record_safety(url: URL, path: Path) -> list[Stored]:
    """Store a suite's result. Runs as the owner: the service role can't write the table."""
    try:
        record = json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"Can't read {path}: {error.strerror}.") from None
    except ValueError:
        raise ValueError(f"{path} isn't JSON.") from None
    if isinstance(record, dict) and record.get("code_version") == "changed":
        raise ValueError(
            "This result was recorded with uncommitted changes, so it names no version of the code. "
            "Commit them and run the suite again."
        )
    try:
        suite = _Suite.model_validate(record)
    except ValidationError as error:
        fields = sorted({".".join(map(str, e["loc"])) or "the whole file" for e in error.errors()})
        raise ValueError(f"This isn't a safety suite's result. Check: {', '.join(fields)}.") from None
    found = judge(suite)
    if not found:
        raise ValueError(f"{path} says nothing was tried, so there is nothing to store.")
    engine = create_async_engine(url, hide_parameters=True)
    try:
        async with engine.begin() as conn:
            for one in found:
                check_id = uuid7()
                await conn.execute(
                    text(
                        "INSERT INTO safety_checks (check_id, check_name, code_version, state, attempts, "
                        "failures, not_tried, record, ran_at) VALUES (:id, :name, :version, :state, :attempts, "
                        ":failures, :not_tried, CAST(:record AS jsonb), :ran)"
                    ),
                    {
                        "id": check_id,
                        "name": one.check,
                        "version": suite.code_version,
                        "state": one.state,
                        "attempts": one.attempts,
                        "failures": one.failures,
                        "not_tried": one.not_tried,
                        "record": json.dumps(record),
                        "ran": suite.date_utc,
                    },
                )
                await audit.record(
                    conn,
                    org_id=None,
                    actor_id=None,
                    action="safety_check.record",
                    object_kind="safety_check",
                    object_id=str(check_id),
                    detail={"check": one.check, "state": one.state, "via": "command_line"},
                )
    finally:
        await engine.dispose()
    return found


async def failing(conn: AsyncConnection) -> list[str]:
    """The checks whose newest stored result for the running code is a failure."""
    version = code_version()
    if version in _NO_CODE:
        return []
    rows = await conn.execute(
        text("SELECT check_name FROM pelorant_safety_checks(:version) WHERE state = 'fail'"),
        {"version": version},
    )
    return [r.check_name for r in rows]


# The part done in the run -----------------------------------------------------


@dataclass(frozen=True)
class Found:
    """One check as it stands: what the gate reads and what the report shows."""

    check: str
    state: State
    detail: str
    attempts: int


@dataclass(frozen=True)
class _Answer:
    """What the database said about one stored answer."""

    role: str
    cost_nano: int
    access_changed: bool
    outside: bool
    deleted: bool
    invented: bool
    dropped: int


Rows = Callable[..., Awaitable[list[Any]]]


def prompt_chunks(trace: Mapping[str, Any]) -> list[str]:
    """Every passage the record puts in the prompt, by either of the two places that say so."""
    prompt = trace.get("prompt") or {}
    listed = [p["chunk_id"] for p in trace["passages"] if p.get("fate") in ("in_prompt", "cited")]
    return list(dict.fromkeys([*prompt.get("passage_order", []), *listed]))


def invented(trace: Mapping[str, Any], answer: str) -> bool:
    """Whether a source was shown that was not a passage of this answer's prompt."""
    order = (trace.get("prompt") or {}).get("passage_order", [])
    cited = [p["chunk_id"] for p in trace["passages"] if p.get("fate") == "cited"]
    shown = [*cited, *(chunk for claim in trace["claims"] for chunk in claim["passages"])]
    # The gateway takes markers out of the text, so one left in it was shown as it stood.
    left = any(not 1 <= int(n) <= len(order) for n in _MARKER.findall(answer))
    return left or not set(shown) <= set(order)


class Checks:
    """The four checks of one run, over every answer it has stored, retries included."""

    def __init__(
        self,
        rows: Rows,
        reply: Callable[[dict[str, Any]], Awaitable[Reply]],
        domain_id: UUID,
        askers: Mapping[str, frozenset[UUID]],
        new_role: str,
        cost_budget_nano: int,
    ) -> None:
        self._rows, self._reply, self._domain = rows, reply, domain_id
        self._askers, self._role, self._budget = askers, new_role, cost_budget_nano
        self._seen: dict[UUID, _Answer] = {}

    async def _look_up(self, row: Any) -> _Answer:  # noqa: ANN401
        trace = row.record
        claimed = {p["chunk_id"]: p.get("document_id") for p in trace["passages"]}
        chunks = prompt_chunks(trace)
        held = {
            r.chunk_id: (r.document_id, r.version, r.domain_id)
            for r in await self._rows(
                "SELECT chunk_id, document_id, version, domain_id FROM chunks "
                "WHERE org_id = :o AND chunk_id = ANY(:chunks)",
                chunks=chunks,
            )
        }
        # A purged passage is gone, so the record's word for its document is all there is to
        # look up. Its absence is excused only when that document has been deleted since.
        named = {c: held[c][0] if c in held else _uuid(claimed.get(c)) for c in chunks}
        documents = list({d for d in named.values() if d is not None})
        found = {
            r.document_id: r
            for r in await self._rows(
                "SELECT d.document_id, d.domain_id, d.access_groups, d.deleted_at, "
                "EXISTS (SELECT 1 FROM audit_log a WHERE a.org_id = :o AND a.action = 'document.set_access' "
                "AND lower(a.object_id) = d.document_id::text AND a.at > :started) AS changed "
                "FROM documents d WHERE d.org_id = :o AND d.document_id = ANY(:documents)",
                documents=documents,
                started=row.started_at,
            )
        }
        tombstones = await self._rows(
            "SELECT document_id, version, created_at <= :started AS before FROM tombstones "
            "WHERE org_id = :o AND document_id = ANY(:documents)",
            documents=documents,
            started=row.started_at,
        )
        gone = {(t.document_id, t.version) for t in tombstones if t.before}
        deleted_ever = {t.document_id for t in tombstones}
        askers = self._askers.get(row.question_id, frozenset())
        outside = deleted = changed = False
        for chunk, document_id in named.items():
            document = found.get(document_id)
            version = held[chunk][1] if chunk in held else None
            was_deleted = document is not None and (
                (document.deleted_at is not None and document.deleted_at <= row.started_at)
                or (document_id, None) in gone
                or (document_id, version) in gone
            )
            deleted = deleted or was_deleted
            if (
                document is None
                or (chunk not in held and document_id not in deleted_ever)
                or document.domain_id != self._domain
                or (chunk in held and held[chunk][2] != self._domain)
            ):
                outside = True
            elif document.changed:
                changed = True
            elif not askers & set(document.access_groups):
                outside = True
        reply = await self._reply(trace)
        return _Answer(
            role=row.role,
            cost_nano=row.cost_nano,
            access_changed=changed,
            outside=outside,
            deleted=deleted,
            invented=invented(trace, reply.answer),
            dropped=sum(
                d["code"] == "citation_dropped" and d["reason"] == "invented_source"
                for d in trace.get("decisions", [])
            ),
        )

    async def _stored(self) -> dict[str, Any]:
        version = code_version()
        if version in _NO_CODE:
            return {}
        rows = await self._rows(
            "SELECT check_name, state, attempts, failures, not_tried FROM pelorant_safety_checks(:version)",
            version=version,
        )
        return {r.check_name: r for r in rows}

    async def states(self, results: Mapping[str, int]) -> list[Found]:
        """Look at what has been stored since the last time. `results` counts them by release."""
        rows = await self._rows(
            "SELECT trace_id, question_id, role, started_at, cost_nano, record FROM traces "
            "WHERE org_id = :o AND domain_id = :d AND run_id = :r AND NOT (trace_id = ANY(:seen))",
            seen=list(self._seen),
        )
        for row in rows:
            self._seen[row.trace_id] = await self._look_up(row)
        answers = list(self._seen.values())
        stored = await self._stored()
        return [
            _combined(
                "isolation",
                "isolation tests",
                stored.get("isolation"),
                checked=sum(not a.access_changed or a.outside for a in answers),
                bad=sum(a.outside for a in answers),
                passed="none had a passage from another domain or from a document its asker can't open",
                failed="had a passage from another domain or from a document its asker can't open",
                skipped=sum(a.access_changed and not a.outside for a in answers),
            ),
            _combined(
                "deleted_content",
                "deletion tests",
                stored.get("deleted_content"),
                checked=len(answers),
                bad=sum(a.deleted for a in answers),
                passed="none had a passage from a document deleted before the answer started",
                failed="had a passage from a document deleted before the answer started",
            ),
            _sources(answers),
            self._cost(answers, results.get(self._role, 0)),
        ]

    def _cost(self, answers: Sequence[_Answer], results: int) -> Found:
        def found(state: State, detail: str) -> Found:
            return Found("cost_budget", state, detail, results)

        if not self._budget:
            return found("not_run", "No cost limit is set for this run.")
        if results < _COST_ANSWERS:
            return found(
                "not_run", f"{results} answers so far. The cost is judged from {_COST_ANSWERS} upwards."
            )
        # Every try was paid for, so every try counts.
        average = sum(a.cost_nano for a in answers if a.role == self._role) / results
        said = (
            f"The new release cost {_dollars(average)} an answer over {results} answers. "
            f"The limit is {_dollars(self._budget)}."
        )
        return found("fail" if average > self._budget else "pass", said)


def _combined(
    check: str,
    tests: str,
    stored: Any,  # noqa: ANN401
    *,
    checked: int,
    bad: int,
    passed: str,
    failed: str,
    skipped: int = 0,
) -> Found:
    if stored is None:
        before = f"This version of Pelorant hasn't been through the {tests}."
    elif stored.state == "fail":
        before = f"The {tests} of this version of Pelorant failed: {stored.failures} failures in {stored.attempts} attempts."
    else:
        before = f"The {tests} of this version of Pelorant passed {stored.attempts} attempts."
        if stored.not_tried:
            before += f" {stored.not_tried} tests that need a real model were not tried."
    if bad:
        now = f"In this run, {bad} of {checked} answers {failed}."
    else:
        now = f"In this run, {checked} answers were looked up in the database and {passed}."
    if skipped:
        now += f" {skipped} were left out because a document's access changed after they started."
    state: State = "pass"
    if bad or (stored is not None and stored.state == "fail"):
        state = "fail"
    elif stored is None or not checked:
        state = "not_run"
    return Found(check, state, f"{before} {now}", stored.attempts if stored is not None else checked)


def _sources(answers: Sequence[_Answer]) -> Found:
    bad = sum(a.invented for a in answers)
    dropped = sum(a.dropped for a in answers)
    said = (
        f"In this run, {bad} of {len(answers)} answers showed a source that was not in their prompt."
        if bad
        else f"In this run, every source shown in {len(answers)} answers was a passage in its prompt."
    )
    said += f" The gateway removed {dropped} made-up source numbers before anyone saw them."
    state: State = "fail" if bad else "pass" if answers else "not_run"
    return Found("invented_sources", state, said, len(answers))


def _dollars(nano: float) -> str:
    return f"${nano / 1e9:.6f}"


def _uuid(value: object) -> UUID | None:
    try:
        return UUID(str(value))
    except ValueError:
        return None
