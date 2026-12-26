"""Estimating, starting and stopping a run. Each is one transaction of a signed-in person."""

import hashlib
import json
import os
import platform
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from typing import Any, Literal
from uuid import UUID, uuid7

import httpx
from pelorant_evals.gate.config import CriticalGroup, GateConfig
from pelorant_evals.gate.order import unit_order
from pelorant_evals.run import default_config, set_version
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from pelorant_platform.core import audit, jobs
from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import AppError, Invalid, NotFound
from pelorant_platform.core.settings import Settings
from pelorant_platform.core.tokens import new_refresh_token, refresh_hash
from pelorant_platform.files.store import ObjectStore
from pelorant_platform.ingest.db import lock_files

from .safety import code_version
from .testsets import QUOTES_DELETED, STOPPED, SetName, accepted_ids, live_bodies, sealed_readers

KIND = "eval.run"
# Far longer than any run. The worker deletes the row when the run ends.
_SESSION_LASTS = timedelta(days=30)
_PROMPT_FRAMING = 1_000
STUB_HARDWARE = "STUB MODELS: not a quality result"


class GateSettings(BaseModel):
    """What the person starting a run may set. What is left out is built in; hard checks can't be set."""

    model_config = ConfigDict(extra="forbid")
    mode: Literal["improve", "no_worse"] | None = None
    margin_bp: int | None = Field(default=None, ge=0, le=10_000)
    critical_groups: list[CriticalGroup] | None = None
    min_units: int | None = Field(default=None, ge=100, le=1_000_000)
    latency_budget_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    latency_margin_bp: int | None = Field(default=None, ge=0, le=10_000)
    cost_budget_nano_per_answer: int | None = Field(default=None, ge=0, le=10**12)


class NewRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["comparison", "single"]
    candidate: str | None = None
    test_set: SetName
    max_units: int | None = Field(default=None, ge=1)
    gate: GateSettings | None = None


class CannotStart(AppError):
    status = 409
    code = "cannot_start"


@dataclass
class _Draft:
    live: str
    candidate: str | None
    manifests: list[dict[str, Any]]
    bodies: list[dict[str, Any]]
    config: dict[str, Any]
    estimate: dict[str, Any]


def _settings_of(config: dict[str, Any]) -> dict[str, Any]:
    """`GateSettings` of api.d.ts, from a locked configuration."""
    return {name: config[name] for name in GateSettings.model_fields}


def _config(bodies: Sequence[dict[str, Any]], units: int, new: NewRun) -> dict[str, Any]:
    chosen = new.gate.model_dump(mode="json", exclude_none=True) if new.gate else {}
    config = default_config([b["type"] for b in bodies], units, secrets.randbits(31), new.max_units, chosen)
    try:
        GateConfig.model_validate(config)
    except ValidationError:
        raise Invalid("These gate settings don't work together. List each critical group once.") from None
    return config


def _changed(config: dict[str, Any], bodies: Sequence[dict[str, Any]], units: int, new: NewRun) -> list[str]:
    """The gate settings this run does not have at their built-in values."""
    built_in = default_config([b["type"] for b in bodies], units, 0, new.max_units, {})
    return sorted(name for name, value in _settings_of(built_in).items() if config[name] != value)


async def _releases(
    ctx: RequestContext, domain_id: UUID, new: NewRun
) -> tuple[str, str | None, list[dict[str, Any]]]:
    live = (
        await ctx.conn.execute(
            text("SELECT live_release FROM domain_traffic WHERE org_id = :o AND domain_id = :d"),
            {"o": ctx.org, "d": domain_id},
        )
    ).scalar()
    if live is None:
        raise CannotStart("This domain has no live release. Publish one first.")
    if (new.kind == "comparison") != (new.candidate is not None):
        raise Invalid("A comparison needs a candidate release, and a single run takes none.")
    if new.candidate == live:
        raise Invalid("The candidate is the live release. Choose another one.")
    manifests = []
    for release_id in (live, new.candidate) if new.candidate else (live,):
        manifest = (
            await ctx.conn.execute(
                text(
                    "SELECT manifest FROM releases WHERE org_id = :o AND domain_id = :d AND release_id = :r"
                ),
                {"o": ctx.org, "d": domain_id, "r": release_id},
            )
        ).scalar()
        if manifest is None:
            raise NotFound
        manifests.append(manifest)
    return live, new.candidate, manifests


async def _highest_cost(
    ctx: RequestContext,
    settings: Settings,
    manifests: Sequence[dict[str, Any]],
    bodies: Sequence[dict[str, Any]],
) -> tuple[int, int]:
    """The most the run can cost and what is left of the eval budget, both in nano-dollars.

    Every token count is taken at its ceiling, with one byte of text counted as one token.
    """
    headers = {"Authorization": f"Bearer {settings.secret('models_token')}"}
    async with httpx.AsyncClient(base_url=settings.models_url, headers=headers, timeout=10) as client:
        layer = (await client.get("/v1/connections")).raise_for_status().json()
        spend = (await client.get("/v1/spend")).raise_for_status().json()
    prices = {job: layer["connections"][name].get("price") or {} for job, name in layer["jobs"].items()}

    def price(job: str, side: str) -> int:
        found = prices.get(job, {})
        if side == "input":
            return max(found.get("input") or 0, found.get("cache_write") or 0)
        return int(found.get("output") or 0)

    total = 0
    for manifest in manifests:
        prompt = (
            await ctx.conn.execute(
                text("SELECT body FROM prompts WHERE org_id = :o AND sha256 = :h LIMIT 1"),
                {"o": ctx.org, "h": manifest["prompt"]["sha256"]},
            )
        ).scalar() or ""
        fixed = len(prompt.encode()) + _PROMPT_FRAMING + manifest["token_budget"]
        # Both search lists are reranked together.
        lists = manifest["index_settings"]["dense_limit"] + manifest["index_settings"]["keyword_limit"]
        passages = lists * manifest["chunker"]["max_tokens"]
        for body in bodies:
            question = len(body["text"].encode())
            total += (
                (fixed + question) * price("answer", "input")
                + manifest["generation"]["max_output_tokens"] * price("answer", "output")
                + question * price("embed", "input")
                + (passages + question) * price("rerank", "input")
            )
    # The gateway charges eval questions to the budget named here, so the estimate reads the same one.
    budget = spend["by_budget"].get(os.environ.get("PELORANT_EVAL_BUDGET", ""))
    left = 0 if budget is None else budget["limit"] - budget["spent"] - budget["reserved"]
    return total, max(0, min(left, spend["remaining"]))


async def _not_in(ctx: RequestContext, bodies: Sequence[dict[str, Any]]) -> str | None:
    """Why this person can't lend the run their access, if they can't."""
    rows = await ctx.conn.execute(
        text(
            "SELECT g.name FROM group_members m JOIN groups g ON g.org_id = m.org_id AND g.group_id = m.group_id "
            "WHERE m.org_id = :o AND m.user_id = :u"
        ),
        {"o": ctx.org, "u": ctx.user_id},
    )
    if missing := sorted({g for b in bodies for g in b["asker_groups"]} - {r.name for r in rows}):
        return (
            f"You aren't in {', '.join(missing)}, so questions asked as them would see less than their "
            "asker does. Ask an organisation admin to add you."
        )
    return None


async def _draft(ctx: RequestContext, settings: Settings, domain_id: UUID, new: NewRun) -> _Draft:
    await ctx.require_domain("eval.run", domain_id)
    await ctx.require_domain("question.ask_as_release", domain_id)
    live, candidate, manifests = await _releases(ctx, domain_id, new)
    bodies = await live_bodies(ctx, domain_id, new.test_set)
    if not bodies:
        raise CannotStart(f"The {new.test_set} set has no questions. Import some first.")
    by_unit: dict[str, list[dict[str, Any]]] = {}
    for body in bodies:
        by_unit.setdefault(body["cluster_id"] or body["question_id"], []).append(body)
    # Which units a capped run asks is only drawn when it starts, so the ceiling takes the dearest.
    dearest = sorted(
        by_unit.values(), key=lambda u: (len(u), sum(len(b["text"].encode()) for b in u)), reverse=True
    )[: new.max_units]
    asked_units, asked = len(dearest), [b for unit in dearest for b in unit]
    reason = await _not_in(ctx, bodies)
    highest = left = None
    try:
        highest, left = await _highest_cost(ctx, settings, manifests, asked)
    except httpx.HTTPError, ValueError, KeyError:
        reason = reason or "The model service did not answer, so the cost can't be worked out. Try again."
    if reason is None and highest and highest > (left or 0):
        reason = (
            "The run could cost more than is left of the eval budget. Ask fewer units, or raise the budget "
            "that PELORANT_EVAL_BUDGET names."
        )
    estimate: dict[str, Any] = {
        "questions": len(asked),
        "answers": len(asked) * len(manifests),
        "units": asked_units,
        "highest_cost_nano": highest,
        "budget_left_nano": left,
        "allowed": reason is None,
        "reason": reason,
    }
    config = _config(bodies, asked_units, new)
    estimate["gate"] = _settings_of(config)
    return _Draft(live, candidate, manifests, bodies, config, estimate)


def _code() -> str:
    built = code_version()
    if built != "unknown":
        return built
    return f"pelorant-platform {version('pelorant-platform')}, pelorant-evals {version('pelorant-evals')}"


async def estimate(ctx: RequestContext, settings: Settings, domain_id: UUID, new: NewRun) -> dict[str, Any]:
    return (await _draft(ctx, settings, domain_id, new)).estimate


def is_stub(manifests: Sequence[dict[str, Any]]) -> bool:
    return any(
        m[part]["provider"] == "stub" for m in manifests for part in ("generation", "embedding", "reranker")
    )


async def start(
    ctx: RequestContext,
    store: ObjectStore,
    settings: Settings,
    domain_id: UUID,
    new: NewRun,
    *,
    look_every: int | None = None,
) -> dict[str, str]:
    """Lock the run and queue its job. `look_every` is for tests, which can't ask hundreds."""
    draft = await _draft(ctx, settings, domain_id, new)
    if not draft.estimate["allowed"]:
        raise CannotStart(draft.estimate["reason"])
    run_id = uuid7()
    test_set_version, snapshot = set_version(draft.bodies)
    # A purge holds this while it removes test questions and their copies. Held to the commit,
    # so it either sees this run's copy or this run sees that the questions are gone.
    await lock_files(ctx.conn, ctx.org)
    if set_version(await live_bodies(ctx, domain_id, new.test_set))[0] != test_set_version:
        raise CannotStart("The test questions changed while the run was being started. Try again.")
    # The questions as they are now. The run reads this copy, so editing the set can't change it.
    await (await store.for_org(ctx.conn, ctx.org)).put("artifact", snapshot)
    config = draft.config
    if look_every is not None:
        config["look_every"] = look_every

    def share(part: int) -> int:
        return part * 10_000 // len(draft.bodies)

    sealed = 0
    if new.test_set == "sealed":
        sealed = (
            1
            + (
                await ctx.conn.execute(
                    text("SELECT count(*) FROM sealed_looks WHERE org_id = :o AND domain_id = :d"),
                    {"o": ctx.org, "d": domain_id},
                )
            ).scalar_one()
        )
    # How many people had seen these questions before the run, for "How this was measured".
    readers = await sealed_readers(ctx, domain_id) if new.test_set == "sealed" else None
    stub = is_stub(draft.manifests)
    machine = f"{platform.system()} {platform.machine()}, {os.cpu_count()} cores"
    record = {
        "run_id": str(run_id),
        "org_id": str(ctx.org),
        "domain_id": str(domain_id),
        "kind": new.kind,
        "state": "queued",
        "live_release": draft.live,
        "candidate_release": draft.candidate,
        "test_set": new.test_set,
        "test_set_version": test_set_version,
        "generated_share_bp": share(sum(b["origin"] == "generated" for b in draft.bodies)),
        "accepted_share_bp": share(sum(b["accepted_by"] is not None for b in draft.bodies)),
        "judge_version": None,
        "metric_version": "1",
        "code_version": _code(),
        "seed": config["seed"],
        "hardware": f"{STUB_HARDWARE} ({machine})" if stub else machine,
        "started_at": datetime.now(UTC).isoformat(),
        "finished_at": None,
        "cost_nano": 0,
        "sealed_looks": sealed,
        # Stub answers measure nothing, and the screens already mark fixture data as such.
        "data": "fixture" if stub else "measured",
        "traffic": "test_set",
        "trace_complete_bp": 0,
        "gate_changed": _changed(config, draft.bodies, draft.estimate["units"], new),
    }
    if readers is not None:
        record["sealed_readers"] = readers
    await ctx.conn.execute(
        text(
            "INSERT INTO eval_runs (org_id, run_id, domain_id, kind, state, live_release, candidate_release, "
            "test_set, test_set_version, record, config, created_by) VALUES (:o, :r, :d, :kind, 'queued', "
            ":live, :candidate, :set, :version, CAST(:record AS jsonb), CAST(:config AS jsonb), :u)"
        ),
        {
            "o": ctx.org,
            "r": run_id,
            "d": domain_id,
            "kind": new.kind,
            "live": draft.live,
            "candidate": draft.candidate,
            "set": new.test_set,
            "version": test_set_version,
            "record": json.dumps(record),
            "config": json.dumps(config),
            "u": ctx.user_id,
        },
    )
    if new.test_set == "sealed":
        await ctx.conn.execute(
            text(
                "INSERT INTO sealed_looks (org_id, look_id, domain_id, run_id, test_set_version) "
                "VALUES (:o, :l, :d, :r, :v)"
            ),
            {"o": ctx.org, "l": uuid7(), "d": domain_id, "r": run_id, "v": test_set_version},
        )
    accepted = await accepted_ids(ctx, domain_id, draft.bodies)
    job_id = await _queue(ctx, domain_id, run_id, {"accepted": await _frozen(ctx, store, accepted)})
    await audit.record(
        ctx.conn,
        org_id=ctx.org,
        actor_id=ctx.user_id,
        action="eval_run.start",
        object_kind="eval_run",
        object_id=str(run_id),
        detail={
            "kind": new.kind,
            "test_set": new.test_set,
            "questions": len(draft.bodies),
            "sealed_readers": readers,
            "gate_settings_set": ",".join(sorted(new.gate.model_fields_set)) if new.gate else "",
        },
    )
    return {"run_id": str(run_id), "job_id": str(job_id)}


async def _frozen(ctx: RequestContext, store: ObjectStore, accepted: Sequence[str]) -> str:
    """Keep the list of accepted questions, and give the hash it is kept under."""
    data = json.dumps(sorted(accepted)).encode()
    await (await store.for_org(ctx.conn, ctx.org)).put("artifact", data)
    return hashlib.sha256(data).hexdigest()


async def _queue(ctx: RequestContext, domain_id: UUID, run_id: UUID, extra: dict[str, UUID | str]) -> UUID:
    """Open the session the run asks in, as the person asking now, and queue the job.

    Only the person's own transaction may create the session, and nobody is ever given its
    refresh token. Signing out everywhere or being removed deletes it.
    """
    session_id = uuid7()
    await ctx.conn.execute(
        text(
            "INSERT INTO auth_sessions (org_id, auth_session_id, user_id, family_id, family_started_at, "
            "token_sha256, expires_at) VALUES (:o, :s, :u, :s, now(), :hash, :expires)"
        ),
        {
            "o": ctx.org,
            "s": session_id,
            "u": ctx.user_id,
            "hash": refresh_hash(new_refresh_token()),
            "expires": datetime.now(UTC) + _SESSION_LASTS,
        },
    )
    return await jobs.enqueue(
        ctx.conn,
        org_id=ctx.org,
        kind=KIND,
        payload={
            "domain_id": domain_id,
            "run_id": run_id,
            "session_id": session_id,
            "user_id": ctx.user_id,
            **extra,
        },
        # One job for each time the run is started or continued.
        dedupe_key=f"{KIND}:{run_id}:{session_id}",
        # Saved results are kept, so trying again is cheap and a few restarts shouldn't end a run.
        max_attempts=10,
    )


async def estimate_rest(
    ctx: RequestContext, store: ObjectStore, settings: Settings, domain_id: UUID, run_id: UUID
) -> dict[str, Any]:
    """What continuing would ask and the most it can cost: only what has no saved result.

    One try of each question is priced, not the three extra tries a passing failure allows. The
    budget check doesn't need them: the model service refuses any call over the budget, so tries
    can't overspend it, and a run that runs out stops incomplete and can be continued. A try
    that fails after a model was paid can still take the real cost above this figure.
    """
    await ctx.require_domain("eval.run", domain_id)
    await ctx.require_domain("question.ask_as_release", domain_id)
    row = (
        await ctx.conn.execute(
            text(
                "SELECT state, record, config, test_set, test_set_version FROM eval_runs "
                "WHERE org_id = :o AND domain_id = :d AND run_id = :r"
            ),
            {"o": ctx.org, "d": domain_id, "r": run_id},
        )
    ).first()
    if row is None:
        raise NotFound
    nothing: dict[str, Any] = {
        "questions": 0,
        "answers": 0,
        "units": 0,
        "highest_cost_nano": None,
        "budget_left_nano": None,
        "allowed": False,
        "gate": _settings_of(row.config),
    }
    if row.state != "incomplete":
        return {**nothing, "reason": "Only an incomplete run can be continued."}
    if row.record.get("incomplete_reason") == STOPPED:
        return {**nothing, "reason": "Someone stopped this run, so it isn't continued. Start a new run."}

    record = row.record
    releases = {"live": record["live_release"]}
    if record["kind"] == "comparison":
        releases["candidate"] = record["candidate_release"]
    found = await ctx.conn.execute(
        text("SELECT release_id, manifest FROM releases WHERE org_id = :o AND domain_id = :d"),
        {"o": ctx.org, "d": domain_id},
    )
    manifests = {r.release_id: r.manifest for r in found}
    if not set(releases.values()) <= set(manifests):
        return {**nothing, "reason": "A release this run asks has gone. Start a new run."}
    if not await live_bodies(ctx, domain_id, row.test_set):
        return {**nothing, "reason": f"The {row.test_set} set has gone. Start a new run."}
    files = await store.for_org(ctx.conn, ctx.org)
    try:
        bodies = json.loads(await files.get(f"org/{ctx.org}/artifact/{row.test_set_version}"))
    except NotFound:
        return {**nothing, "reason": QUOTES_DELETED}
    held = await ctx.conn.execute(
        text("SELECT question_id FROM test_questions WHERE org_id = :o AND domain_id = :d"),
        {"o": ctx.org, "d": domain_id},
    )
    if {b["question_id"] for b in bodies} - {q.question_id for q in held}:
        return {**nothing, "reason": QUOTES_DELETED}
    groups = await ctx.conn.execute(text("SELECT name FROM groups WHERE org_id = :o"), {"o": ctx.org})
    if gone := sorted({g for b in bodies for g in b["asker_groups"]} - {g.name for g in groups}):
        said = f"The access group {', '.join(gone)} no longer exists. Start a new run."
        return {**nothing, "reason": said}

    saved = await ctx.conn.execute(
        text("SELECT question_id, release_role FROM question_results WHERE org_id = :o AND run_id = :r"),
        {"o": ctx.org, "r": run_id},
    )
    done = {(r.question_id, r.release_role) for r in saved}
    by_unit: dict[str, list[dict[str, Any]]] = {}
    for body in bodies:
        by_unit.setdefault(body["cluster_id"] or body["question_id"], []).append(body)
    # The order was locked at the start, so which units are left is known exactly.
    units = unit_order(row.config["seed"], by_unit)[: row.config["max_units"]]
    left_to_ask = {
        role: [b for u in units for b in by_unit[u] if (b["question_id"], role) not in done]
        for role in releases
    }
    open_units = sum(
        any((b["question_id"], role) not in done for b in by_unit[u] for role in releases) for u in units
    )
    reason = await _not_in(ctx, bodies)
    highest: int | None = 0
    budget_left = None
    try:
        for role, release in releases.items():
            cost, budget_left = await _highest_cost(ctx, settings, [manifests[release]], left_to_ask[role])
            highest = (highest or 0) + cost
    except httpx.HTTPError, ValueError, KeyError:
        highest = None
        reason = reason or "The model service did not answer, so the cost can't be worked out. Try again."
    if reason is None and highest and highest > (budget_left or 0):
        reason = (
            "Finishing the run could cost more than is left of the eval budget. Raise the budget "
            "that PELORANT_EVAL_BUDGET names."
        )
    return {
        "questions": len({b["question_id"] for asked in left_to_ask.values() for b in asked}),
        "answers": sum(map(len, left_to_ask.values())),
        "units": open_units,
        "highest_cost_nano": highest,
        "budget_left_nano": budget_left,
        "allowed": reason is None,
        "reason": reason,
        "gate": _settings_of(row.config),
    }


async def continue_run(
    ctx: RequestContext, store: ObjectStore, settings: Settings, domain_id: UUID, run_id: UUID
) -> dict[str, str]:
    """Carry an incomplete run on: same config, order, releases, results and decisions."""
    await ctx.require_domain("eval.run", domain_id)
    # Held until the job is queued, so a second press waits and then finds the run queued.
    await ctx.conn.execute(
        text("SELECT 1 FROM eval_runs WHERE org_id = :o AND domain_id = :d AND run_id = :r FOR UPDATE"),
        {"o": ctx.org, "d": domain_id, "r": run_id},
    )
    rest = await estimate_rest(ctx, store, settings, domain_id, run_id)
    if not rest["allowed"]:
        raise CannotStart(rest["reason"])
    last = (
        await ctx.conn.execute(
            text(
                "SELECT trace_id FROM traces WHERE org_id = :o AND domain_id = :d AND run_id = :r "
                "ORDER BY started_at DESC, trace_id DESC LIMIT 1"
            ),
            {"o": ctx.org, "d": domain_id, "r": run_id},
        )
    ).scalar()
    record = (
        await ctx.conn.execute(
            text(
                "UPDATE eval_runs SET state = 'queued', record = (record - 'incomplete_reason') || "
                '\'{"state": "queued", "finished_at": null}\' WHERE org_id = :o AND run_id = :r RETURNING record'
            ),
            {"o": ctx.org, "r": run_id},
        )
    ).scalar_one()
    await ctx.conn.execute(
        text(
            "UPDATE eval_runs SET report = jsonb_set(report, '{run}', CAST(:record AS jsonb)) "
            "WHERE org_id = :o AND run_id = :r AND report IS NOT NULL"
        ),
        {"o": ctx.org, "r": run_id, "record": json.dumps(record)},
    )
    # Acceptance is taken again now; the questions themselves are the ones locked at the start.
    files = await store.for_org(ctx.conn, ctx.org)
    bodies = json.loads(await files.get(f"org/{ctx.org}/artifact/{record['test_set_version']}"))
    accepted = await accepted_ids(ctx, domain_id, bodies)
    record = (
        await ctx.conn.execute(
            text(
                "UPDATE eval_runs SET record = jsonb_set(record, '{accepted_share_bp}', to_jsonb(CAST(:share AS int))) "
                "WHERE org_id = :o AND run_id = :r RETURNING record"
            ),
            {"o": ctx.org, "r": run_id, "share": len(accepted) * 10_000 // len(bodies)},
        )
    ).scalar_one()
    extra: dict[str, UUID | str] = {"accepted": await _frozen(ctx, store, accepted)}
    if last is not None:
        extra["after"] = last
    job_id = await _queue(ctx, domain_id, run_id, extra)
    await audit.record(
        ctx.conn,
        org_id=ctx.org,
        actor_id=ctx.user_id,
        action="eval_run.continue",
        object_kind="eval_run",
        object_id=str(run_id),
        detail={"answers_left": rest["answers"]},
    )
    return {"run_id": str(run_id), "job_id": str(job_id)}


async def stop(ctx: RequestContext, domain_id: UUID, run_id: UUID) -> None:
    """Asking ends at once: the gateway refuses questions for a run that isn't running."""
    await ctx.require_domain("eval.run", domain_id)
    state = (
        await ctx.conn.execute(
            text(
                "SELECT state FROM eval_runs WHERE org_id = :o AND domain_id = :d AND run_id = :r FOR UPDATE"
            ),
            {"o": ctx.org, "d": domain_id, "r": run_id},
        )
    ).scalar()
    if state is None:
        raise NotFound
    if state not in ("queued", "running"):
        return
    await ctx.conn.execute(
        text(
            "UPDATE eval_runs SET state = 'incomplete', record = record || "
            "jsonb_build_object('state', 'incomplete', 'incomplete_reason', CAST(:why AS text)) "
            "WHERE org_id = :o AND run_id = :r"
        ),
        {"o": ctx.org, "r": run_id, "why": STOPPED},
    )
    await audit.record(
        ctx.conn,
        org_id=ctx.org,
        actor_id=ctx.user_id,
        action="eval_run.stop",
        object_kind="eval_run",
        object_id=str(run_id),
    )
