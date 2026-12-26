"""The `eval.run` job: asks through the gateway as the person who started the run.

The stored record of an answer is what counts, never the reply stream. So a question whose record
exists is never asked again, however the last worker died.
"""

import asyncio
import json
import logging
import os
from collections import Counter
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

import httpx
from pelorant_evals.metrics import EvidenceSpan, Gold, parse_key, resolve_quote
from pelorant_evals.run import (
    PAUSES,
    Ended,
    Item,
    Plan,
    Reply,
    Result,
    Role,
    Stop,
    build,
    execute,
    unavailable,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from pelorant_platform.core.context import request_context
from pelorant_platform.core.db import Database
from pelorant_platform.core.errors import Forbidden, NotFound, Unauthorised
from pelorant_platform.core.jobs import Job, JobWorker
from pelorant_platform.core.settings import Settings
from pelorant_platform.core.tokens import Identity, TokenKeys
from pelorant_platform.files.store import ObjectStore, OrgFiles

from .safety import Checks, Found
from .testsets import QUOTES_DELETED, STOPPED, in_text, nfc

log = logging.getLogger("pelorant.worker")

# The gateway's deadline is 30 seconds and its record follows. After a worker dies, a question
# it had sent may still be on the way, so wait this long before deciding it was never asked.
SETTLE = 45.0
_RECORD_WAIT = 20.0
_TRIES = 3

_REASONS = {
    "stopped": STOPPED,
    "no_signing_key": (
        "This worker can't ask the gateway: it was not given the token_signing secret. "
        "Give it to the worker, then start a new run."
    ),
    "signed_out": "The person the run asks as signed out everywhere or was removed. You can continue the run.",
    "access_lost": "The person the run asks as may no longer ask as a release. Someone who may can continue it.",
    "groups_changed": "The person the run asks as is no longer in every group the questions are asked as.",
    "access_removed": "A source was removed while an answer was being written. Start a new run.",
    "models_unavailable": (
        "A model service did not respond, so nothing is said about either release. "
        "Continue the run when it does."
    ),
    "over_budget": "The spending limit for evaluations was reached. Continue the run once it is raised.",
    "gateway_unavailable": "The gateway did not respond. Continue the run when it does.",
    "record_missing": "An answer was given but its record wasn't stored. Continuing the run asks it again.",
    "worker_failed": (
        "The run failed on our side after several tries. Continue it to carry on from the saved answers."
    ),
    "hard_check_failed": "A hard check failed, so the run stopped. The report says which one and why.",
    "test_set_deleted": QUOTES_DELETED,
}


class _QuestionsGone(Exception):
    """A document was deleted, and questions that quote it went with it."""


class Claimed(Protocol):
    """What a worker hands a job: the job, and a progress report that also keeps its lease."""

    @property
    def job(self) -> Job: ...
    async def progress(self, done: int, total: int, stage: str) -> None: ...


@dataclass
class _Run:
    db: Database
    job: Job
    settings: Settings
    files: OrgFiles
    org_id: UUID
    domain_id: UUID
    run_id: UUID
    identity: Identity
    record: dict[str, Any]
    config: dict[str, Any]
    report: dict[str, Any] | None
    after: UUID | None
    """The last trace stored before the run was continued; tries are counted from there."""
    groups: dict[str, UUID] = field(default_factory=dict)
    replies: dict[str, Reply] = field(default_factory=dict)

    def system(self) -> AbstractAsyncContextManager[AsyncConnection]:
        """A transaction as the worker, limited to the job's organisation."""
        return JobWorker(self.db).session(self.job)

    async def rows(self, sql: str, **values: object) -> list[Any]:
        async with self.system() as conn:
            result = await conn.execute(
                text(sql), {"o": self.org_id, "r": self.run_id, "d": self.domain_id, **values}
            )
            return list(result) if result.returns_rows else []

    async def lost_access(self) -> str | None:
        """Ask again, as that person, whether they may still do this."""
        try:
            async with request_context(self.db, self.identity, self.org_id) as ctx:
                await ctx.require_domain("eval.run", self.domain_id)
                await ctx.require_domain("question.ask_as_release", self.domain_id)
                rows = await ctx.conn.execute(
                    text("SELECT group_id FROM group_members WHERE org_id = :o AND user_id = :u"),
                    {"o": self.org_id, "u": ctx.user_id},
                )
                mine = {r.group_id for r in rows}
        except Unauthorised:
            return "signed_out"
        except NotFound, Forbidden:
            return "access_lost"
        return None if set(self.groups.values()) <= mine else "groups_changed"

    async def trace(self, where: str, **values: object) -> Reply | None:
        rows = await self.rows(
            f"SELECT record FROM traces WHERE org_id = :o AND domain_id = :d AND {where} "  # noqa: S608
            "ORDER BY started_at, trace_id LIMIT 1",
            **values,
        )
        if not rows:
            return None
        return await self.reply(rows[0].record)

    async def reply(self, record: dict[str, Any]) -> Reply:
        if record["trace_id"] not in self.replies:
            answer = record["answer"]
            body = ""
            if answer and answer["text_ref"]:
                body = (await self.files.get(f"org/{self.org_id}/artifact/{answer['text_ref']}")).decode()
            self.replies[record["trace_id"]] = Reply(record, body)
        return self.replies[record["trace_id"]]


class _Gateway:
    """Asks one question of one release, never past an answer that is already stored."""

    def __init__(self, run: _Run, client: httpx.AsyncClient, settle: float) -> None:
        self.run, self.client, self.settle = run, client, settle
        self.keys: TokenKeys | None = None

    def _keys(self) -> TokenKeys:
        # A worker without the key would otherwise fail ten times and never say why.
        if self.keys is None:
            try:
                self.keys = TokenKeys(self.run.settings.key("token_signing"))
            except OSError:
                raise Stop("no_signing_key") from None
        return self.keys

    async def ask(self, item: Item, role: Role) -> Reply:
        found, _ = await self._stored(item, role)
        return self._checked(item, found) if found else await self.again(item, role)

    async def again(self, item: Item, role: Role) -> Reply:
        _, before = await self._stored(item, role)
        trace_id = await self._post(item, role)
        deadline = asyncio.get_running_loop().time() + (_RECORD_WAIT if trace_id else self.settle)
        while True:
            found, stored = await self._stored(item, role)
            # The new try's record: by its ID, or any new one if the reply was lost on the way.
            if found and (found.trace["trace_id"] == trace_id if trace_id else len(stored) > len(before)):
                return self._checked(item, found)
            if asyncio.get_running_loop().time() >= deadline:
                raise Stop("record_missing" if trace_id else "gateway_unavailable")
            await asyncio.sleep(0.05)

    async def _stored(self, item: Item, role: Role) -> tuple[Reply | None, list[str]]:
        """What the records say about this question, and the IDs of every stored try.

        The first try that got an answer of any kind is the result, for good. Failing that, the
        latest try made since the run was last continued, with how many there have been: counted
        from the records, so a worker killed during a pause doesn't start the count again.
        """
        rows = await self.run.rows(
            "SELECT record, (started_at, trace_id) > (SELECT a.started_at, a.trace_id FROM traces a "
            "WHERE a.org_id = :o AND a.trace_id = :after) AS recent FROM traces WHERE org_id = :o "
            "AND domain_id = :d AND run_id = :r AND question_id = :q AND role = :role "
            "ORDER BY started_at, trace_id",
            q=item.question_id,
            role=role,
            after=self.run.after,
        )
        stored = [r.record["trace_id"] for r in rows]
        for row in rows:
            if not unavailable(row.record):
                return await self.run.reply(row.record), stored
        recent = [r.record for r in rows if self.run.after is None or r.recent]
        if not recent:
            return None, stored
        return replace(await self.run.reply(recent[-1]), tries=len(recent)), stored

    def _checked(self, item: Item, reply: Reply) -> Reply:
        if sorted(reply.trace["access"]["groups"]) != sorted(item.askers):
            raise Stop("groups_changed")
        return reply

    async def _post(self, item: Item, role: Role) -> str | None:
        """The trace ID the gateway gave, or None if the reply was lost after the question was sent."""
        run = self.run
        # From the moment a document is deleted, a question that quotes it isn't sent again: the
        # record of asking it would keep the words the purge is removing.
        if not await run.rows(
            "SELECT 1 FROM test_questions q WHERE q.org_id = :o AND q.domain_id = :d AND q.question_id = :q "
            "AND NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.org_id = q.org_id "
            "AND t.document_id = ANY(q.documents) AND t.purged_at IS NULL)",
            q=item.question_id,
        ):
            raise Stop("test_set_deleted")
        body: dict[str, object] = {
            "domain_id": str(run.domain_id),
            "question": item.text,
            "release_id": run.record[f"{role}_release"],
            "eval": {
                "run_id": str(run.run_id),
                "question_id": item.question_id,
                "role": role,
                "as_groups": list(item.askers),
            },
        }
        if item.as_of:
            body["as_of"] = item.as_of
        failures = 0
        while True:
            token = self._keys().issue(run.identity, "gateway")
            try:
                async with self.client.stream(
                    "POST", "/v1/ask", json=body, headers={"Authorization": f"Bearer {token}"}
                ) as response:
                    status = response.status_code
                    if status == 200:
                        return await _accepted(response)
                    wait = response.headers.get("Retry-After", "1")
            except httpx.ConnectError:
                status, wait = 503, "1"  # never sent, so sending again is safe
            except httpx.HTTPError:
                return None
            if status == 429:  # refused before anything was read or paid for
                await asyncio.sleep(min(float(wait), 60.0))
                continue
            if status in (401, 403, 404):
                raise Stop("access_lost")
            if status < 500:
                raise RuntimeError(f"the gateway refused a question with status {status}")
            failures += 1
            if failures >= _TRIES:
                raise Stop("gateway_unavailable")
            await asyncio.sleep(failures)


async def _accepted(response: httpx.Response) -> str | None:
    """Read the whole stream, so the gateway has finished, and keep the trace ID."""
    trace_id = None
    event = ""
    try:
        async for line in response.aiter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: ") and event == "accepted":
                trace_id = str(json.loads(line[6:])["trace_id"])
    except httpx.HTTPError:
        log.warning("an answer stream broke; its stored record decides")
    return trace_id


class _NoMoreAsking:
    """For the last try of a job that keeps failing: what is saved is judged, nothing is asked."""

    async def ask(self, item: Item, role: Role) -> Reply:
        raise Stop("worker_failed")

    async def again(self, item: Item, role: Role) -> Reply:
        raise Stop("worker_failed")


class _Store:
    def __init__(self, run: _Run, claimed: Claimed, plan: Plan, names: dict[str, Any]) -> None:
        self.run, self.claimed, self.plan, self.names = run, claimed, plan, names
        self.found: list[Found] = []
        askers = {i.question_id: frozenset(map(UUID, i.askers)) for i in plan.items}
        self._checks = Checks(
            run.rows,
            run.reply,
            run.domain_id,
            askers,
            plan.roles[-1],
            plan.config["cost_budget_nano_per_answer"],
        )

    async def checks(self, results: Sequence[Result]) -> dict[str, str]:
        found = await self._checks.states(Counter(r.role for r in results))
        order = self.plan.config["hard_checks"]
        # A run locked before a check existed doesn't ask for it.
        self.found = sorted((f for f in found if f.check in order), key=lambda f: order.index(f.check))
        return {f.check: f.state for f in self.found}

    async def results(self) -> list[Result]:
        rows = await self.run.rows(
            "SELECT question_id, release_role, unit_id, unit_order, trace_id, scores, groups, failed, lost_at "
            "FROM question_results WHERE org_id = :o AND run_id = :r ORDER BY unit_order, question_id, release_role"
        )
        found = [
            Result(r.question_id, r.unit_id, r.unit_order, r.release_role, str(r.trace_id), r.scores,
                   tuple(r.groups), r.failed, r.lost_at)
            for r in rows
        ]  # fmt: skip
        for result in found:
            await self.run.trace("trace_id = :t", t=UUID(result.trace_id))
        return found

    async def save(self, result: Result) -> None:
        await self.run.rows(
            "INSERT INTO question_results (org_id, run_id, question_id, release_role, unit_id, unit_order, "
            "trace_id, scores, groups, failed, lost_at) VALUES (:o, :r, :q, :role, :u, :n, :t, "
            "CAST(:scores AS jsonb), :groups, :failed, :lost) ON CONFLICT DO NOTHING",
            q=result.question_id,
            role=result.role,
            u=result.unit_id,
            n=result.order,
            t=UUID(result.trace_id),
            scores=json.dumps(result.scores),
            groups=list(result.groups),
            failed=result.failed,
            lost=result.lost_at,
        )
        # The settings are locked once there is a result to read them with.
        await self.run.rows(
            "UPDATE eval_runs SET locked_at = now() WHERE org_id = :o AND run_id = :r AND locked_at IS NULL"
        )

    async def progress(self, done: int, total: int, stage: str) -> None:
        await self.claimed.progress(done, total, stage)

    async def stopped(self) -> str | None:
        state = (await self.run.rows("SELECT state FROM eval_runs WHERE org_id = :o AND run_id = :r"))[
            0
        ].state
        return "stopped" if state == "incomplete" else await self.run.lost_access()

    async def look(
        self, decision: dict[str, Any] | None, results: Sequence[Result], *, interrupted: bool = False
    ) -> dict[str, Any] | None:
        if decision is not None:
            if interrupted:
                # An interrupted run may be continued and reach this look for real, and saved
                # looks are never changed. So an interruption is numbered below zero.
                rows = await self.run.rows(
                    "SELECT least(min(look), 0) - 1 AS number FROM gate_decisions "
                    "WHERE org_id = :o AND run_id = :r"
                )
                await self._keep(decision, rows[0].number)
            else:
                decision = await self._standing(decision)
        await _publish(self.run, self.plan, self.names, self.found, results, decision)
        return decision

    async def _keep(self, decision: dict[str, Any], number: int) -> bool:
        return bool(
            await self.run.rows(
                "INSERT INTO gate_decisions (org_id, decision_id, run_id, look, decision, record) VALUES "
                "(:o, :id, :r, :look, :decision, CAST(:record AS jsonb)) "
                "ON CONFLICT (org_id, run_id, look) DO NOTHING RETURNING look",
                id=UUID(decision["decision_id"]),
                look=number,
                decision=decision["decision"],
                record=json.dumps(decision),
            )
        )

    async def _standing(self, decision: dict[str, Any]) -> dict[str, Any]:
        """Save this look, or give back the one already saved. A decision made is not made again.

        Except for a hard check that has failed since: that is kept beside the old one, later in
        the numbering, where whoever promotes reads it first (`gate.md`).
        """
        if await self._keep(decision, decision["look"]):
            return decision
        rows = await self.run.rows(
            "SELECT record FROM gate_decisions WHERE org_id = :o AND run_id = :r AND look = :look",
            look=decision["look"],
        )
        old: dict[str, Any] = rows[0].record
        if not _check_failed(decision) or _check_failed(old):
            return old
        last = await self.run.rows(
            "SELECT greatest(max(look), 0) + 1 AS number FROM gate_decisions WHERE org_id = :o AND run_id = :r"
        )
        await self._keep(decision, last[0].number)
        return decision


def _check_failed(decision: dict[str, Any]) -> bool:
    return any(r["code"] == "hard_check" and r.get("value") == "fail" for r in decision["reasons"])


async def _publish(
    run: _Run,
    plan: Plan,
    names: dict[str, Any],
    checks: Sequence[Found],
    results: Sequence[Result],
    decision: dict[str, Any] | None,
    ended: Ended | None = None,
) -> None:
    """Write the run's record and report together, from what is saved."""
    cost = await run.rows(
        "SELECT coalesce(sum(cost_nano), 0) AS cost FROM traces WHERE org_id = :o AND run_id = :r"
    )
    measured = build(plan, results, run.replies, decision)
    complete = sum(bool(run.replies[r.trace_id].trace["complete"]) for r in results)
    async with run.system() as conn:
        row = (
            await conn.execute(
                text("SELECT state, record FROM eval_runs WHERE org_id = :o AND run_id = :r FOR UPDATE"),
                {"o": run.org_id, "r": run.run_id},
            )
        ).one()
        record = {**row.record, "cost_nano": int(cost[0].cost)}
        record["trace_complete_bp"] = complete * 10_000 // len(results) if results else 0
        if ended is not None:
            record["state"] = ended.state
            record["finished_at"] = datetime.now(UTC).isoformat()
            if ended.reason is not None:
                record["incomplete_reason"] = _REASONS.get(ended.reason, ended.reason)
        report = {
            **measured,
            **names["report"],
            "hard_checks": [
                {
                    "check": f.check,
                    "state": f.state,
                    "detail": f.detail,
                    "attempts": f.attempts,
                    "run_id": str(run.run_id),
                }
                for f in checks
            ],
            "run": record,
            "config": run.config,
            "decision": decision,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        await conn.execute(
            text(
                "UPDATE eval_runs SET state = :state, record = CAST(:record AS jsonb), "
                "report = CAST(:report AS jsonb) WHERE org_id = :o AND run_id = :r"
            ),
            {
                "o": run.org_id,
                "r": run.run_id,
                "state": record["state"],
                "record": json.dumps(record),
                "report": json.dumps(report),
            },
        )


def _changes(before: object, after: object, path: str = "") -> list[dict[str, str | None]]:
    if isinstance(before, dict) and isinstance(after, dict):
        return [
            change
            for key in sorted(before.keys() | after.keys())
            for change in _changes(before.get(key), after.get(key), f"{path}.{key}" if path else key)
        ]
    if before == after:
        return []

    def show(value: object) -> str | None:
        if value is None or isinstance(value, str):
            return value
        # A list of documents is too long to show. Its size says what a reader needs first.
        return f"{len(value)} items" if isinstance(value, list) else json.dumps(value)

    return [{"path": path, "before": show(before), "after": show(after)}]


async def _load(run: _Run) -> tuple[Plan, dict[str, Any]]:
    """The locked questions, their evidence in each release's text, and what the report names."""
    record = run.record
    roles: tuple[Role, ...] = ("live", "candidate") if record["kind"] == "comparison" else ("live",)
    try:
        snapshot = await run.files.get(f"org/{run.org_id}/artifact/{record['test_set_version']}")
    except NotFound:
        raise _QuestionsGone from None
    bodies: list[dict[str, Any]] = json.loads(snapshot)
    # The copy can outlast this domain's questions when another domain holds the same ones.
    held = await run.rows("SELECT question_id FROM test_questions WHERE org_id = :o AND domain_id = :d")
    if {b["question_id"] for b in bodies} - {q.question_id for q in held}:
        raise _QuestionsGone
    run.groups = {
        r.name: r.group_id
        for r in await run.rows("SELECT group_id, name FROM groups WHERE org_id = :o")
        if any(r.name in b["asker_groups"] for b in bodies)
    }
    documents = {
        r.external_id: r.document_id
        for r in await run.rows(
            "SELECT external_id, document_id FROM documents WHERE org_id = :o AND domain_id = :d AND deleted_at IS NULL"
        )
    }
    releases = {
        r.release_id: r
        for r in await run.rows(
            "SELECT release_id, number, manifest FROM releases WHERE org_id = :o AND domain_id = :d"
        )
    }
    used = {role: releases[record[f"{role}_release"]] for role in roles}
    texts: dict[tuple[str, str, str], str | None] = {}

    async def span(parser: str, doc_id: str, version: str, quote: str) -> EvidenceSpan | None:
        document_id = documents.get(doc_id)
        if document_id is None:
            return None
        key = (parser, str(document_id), version)
        if key not in texts:
            rows = await run.rows(
                "SELECT text_ref FROM parsed_versions WHERE org_id = :o AND document_id = :doc AND version = :v "
                "AND parser = :p",
                doc=document_id,
                v=version,
                p=parser,
            )
            texts[key] = nfc((await run.files.get(rows[0].text_ref)).decode()) if rows else None
        body = texts[key]
        found = None if body is None else in_text(quote, body)
        if body is None or found is None:
            return None
        return resolve_quote(str(document_id), version, body, found)

    # Who had accepted what when the run was started or last continued, frozen then.
    accepted: set[str] = set()
    if ref := run.job.payload.get("accepted"):
        accepted = set(json.loads(await run.files.get(f"org/{run.org_id}/artifact/{ref}")))
    items = []
    for body in bodies:
        answerable = body["key"]["type"] != "refusal"
        gold: dict[Role, Gold | None] = {}
        for role, release in used.items():
            parser = release.manifest["parser"]
            name = f"{parser['name']}:{parser['version']}"
            spans = [
                await span(name, e["doc_id"], str(e["version"]), e["quote"])
                for e in body["evidence"]
                if answerable
            ]
            if body["evidence_not_found"] or any(s is None for s in spans):
                gold[role] = None
            else:
                gold[role] = Gold(
                    question_id=body["question_id"],
                    answerable=answerable,
                    evidence=tuple(s for s in spans if s is not None),
                    evidence_mode=body["evidence_mode"],
                )
        items.append(
            Item(
                question_id=body["question_id"],
                unit_id=body["cluster_id"] or body["question_id"],
                groups=(body["type"],),
                accepted=body["question_id"] in accepted,
                generated=body["origin"] == "generated",
                text=body["text"],
                as_of=body["as_of"],
                key=parse_key(body["key"]),
                # A group that no longer exists has no ID, and the access check stops the run.
                askers=tuple(str(run.groups.get(g, UUID(int=0))) for g in body["asker_groups"]),
                gold=gold,
            )
        )
        for group in body["asker_groups"]:
            run.groups.setdefault(group, UUID(int=0))
    hard = dict.fromkeys(run.config["hard_checks"], "not_run")
    plan = Plan(str(run.run_id), run.config, items, roles, hard)
    names = (
        await run.rows(
            "SELECT o.name AS organisation, d.name AS domain FROM orgs o JOIN domains d ON d.org_id = o.org_id "
            "WHERE o.org_id = :o AND d.domain_id = :d"
        )
    )[0]
    candidate = used.get("candidate")
    report = {
        "names": {
            "organisation": names.organisation,
            "domain": names.domain,
            "live": str(used["live"].number),
            "candidate": None if candidate is None else str(candidate.number),
        },
        "manifest_changes": [] if candidate is None else _changes(used["live"].manifest, candidate.manifest),
        "judge": None,
    }
    return plan, {"report": report}


async def _open(db: Database, settings: Settings, job: Job) -> _Run | None:
    """The run of this job, or None when there is nothing left to do."""
    org_id, run_id = job.org_id, UUID(str(job.payload["run_id"]))
    if org_id is None:
        raise RuntimeError("an eval job needs an organisation")
    domain_id = UUID(str(job.payload["domain_id"]))
    async with JobWorker(db).session(job) as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT record, config, report, created_by FROM eval_runs "
                    "WHERE org_id = :o AND domain_id = :d AND run_id = :r"
                ),
                {"o": org_id, "d": domain_id, "r": run_id},
            )
        ).first()
        newest = await conn.execute(
            text(
                "SELECT job_id FROM jobs WHERE org_id = :o AND kind = :kind AND payload->>'run_id' = :r "
                "ORDER BY job_id DESC LIMIT 1"
            ),
            {"o": org_id, "kind": job.kind, "r": str(run_id)},
        )
        # A run that was continued belongs to its new job, even if the old one is retried.
        if row is None or row.record["finished_at"] is not None or newest.scalar() != job.job_id:
            return None
        files = await ObjectStore(settings).for_org(conn, org_id)
    # Whoever continued a run lends it their access from then on.
    user_id = UUID(str(job.payload["user_id"])) if "user_id" in job.payload else row.created_by
    identity = Identity(user_id, org_id, UUID(str(job.payload["session_id"])))
    after = job.payload.get("after")
    return _Run(
        db, job, settings, files, org_id, domain_id, run_id, identity, row.record, row.config, row.report,
        None if after is None else UUID(str(after)),
    )  # fmt: skip


async def _close_session(run: _Run) -> None:
    try:
        async with request_context(run.db, run.identity, run.org_id) as ctx:
            await ctx.conn.execute(
                text("DELETE FROM auth_sessions WHERE auth_session_id = :s"), {"s": run.identity.session_id}
            )
    except Unauthorised, NotFound:
        pass  # already gone


async def carry_out(
    db: Database,
    settings: Settings,
    claimed: Claimed,
    *,
    gateway_url: str,
    settle: float = SETTLE,
    at_once: int = 1,
    pauses: Sequence[float] = PAUSES,
) -> None:
    """Do the run's job. The job's last try asks nothing: it only ends the run.

    A worker that dies on an earlier try leaves the job to be claimed again, so the run is
    ended even when nothing lived long enough to notice the failure.
    """
    job = claimed.job
    closing = job.attempts >= job.max_attempts
    try:
        run = await _open(db, settings, job)
        if run is None:
            return
        plan, names = await _load(run)
        store = _Store(run, claimed, plan, names)
        # The gateway only answers for a run that is running. A stopped run stays stopped.
        await run.rows(
            "UPDATE eval_runs SET state = 'running', record = record || '{\"state\": \"running\"}' "
            "WHERE org_id = :o AND run_id = :r AND state = 'queued'"
        )
        if closing:
            ended = await execute(plan, _NoMoreAsking(), store)
        else:
            if job.attempts > 1:
                await claimed.progress(0, len(plan.items), "settling")
                await asyncio.sleep(settle)
            async with httpx.AsyncClient(base_url=gateway_url, timeout=60) as client:
                gateway = _Gateway(run, client, settle)
                ended = await execute(plan, gateway, store, at_once=at_once, pauses=pauses)
        await _publish(run, plan, names, store.found, await store.results(), ended.decision, ended)
    except _QuestionsGone:
        # There is nothing to report on. A report the run already had stays.
        await _end_unreported(db, job, _REASONS["test_set_deleted"])
        if run is not None:
            await _close_session(run)
        return
    except Exception:
        if closing:
            log.exception("eval run %s can't be reported", job.payload["run_id"])
            await _end_unreported(db, job, _REASONS["worker_failed"])
        raise  # the queue tries again, and saved results are kept
    await _close_session(run)
    if ended.reason == "worker_failed":
        raise RuntimeError("the run failed on every try")


async def _end_unreported(db: Database, job: Job, reason: str) -> None:
    """When the report can't be written, the run still doesn't stay `running`."""
    finished = json.dumps(
        {
            "state": "incomplete",
            "incomplete_reason": reason,
            "finished_at": datetime.now(UTC).isoformat(),
        }
    )
    async with JobWorker(db).session(job) as conn:
        await conn.execute(
            text(
                "UPDATE eval_runs SET state = 'incomplete', record = record || CAST(:end AS jsonb), "
                "report = jsonb_set(report, '{run}', record || CAST(:end AS jsonb)) "
                "WHERE org_id = :o AND run_id = :r AND state IN ('queued', 'running')"
            ),
            {"o": job.org_id, "r": UUID(str(job.payload["run_id"])), "end": finished},
        )


async def handle(claimed: Claimed) -> None:
    """The line for the worker's list of job kinds: `"eval.run": handle`."""
    settings = Settings.from_env()
    db = Database(settings.app_url())
    try:
        url = os.environ.get("PELORANT_GATEWAY_URL", "http://127.0.0.1:58088")
        await carry_out(db, settings, claimed, gateway_url=url)
    finally:
        await db.close()
