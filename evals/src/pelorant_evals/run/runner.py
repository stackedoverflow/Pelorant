"""The loop of one run: questions in the gate's order, a look after each batch, stop when decided."""

import asyncio
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from pelorant_evals.gate import decide
from pelorant_evals.gate.engine import FINAL
from pelorant_evals.gate.order import unit_order
from pelorant_evals.metrics import Answered, AnswerKey, Gold, parse_trace, score_answer
from pelorant_evals.metrics.compare import lost_stage as _lost_at

Role = Literal["live", "candidate"]
PRIMARY = "answer.correct"
TIME = "speed.total_ms"

# Reasons a model call failed that say nothing about the release. Any other failure is the
# release's own: it timed out, errored or sent back something broken.
UNAVAILABLE = frozenset(
    {
        "unreachable",
        "over_budget",
        "paid_calls_off",
        "ledger_unavailable",
        "provider_error",
        "provider_auth",
        "rate_limited",
        "not_configured",
        "local_only_violation",
        "unauthorised",
        "model_mismatch",
    }
)
# The unavailability that may pass by itself. A run waits these out and asks the question again.
PASSING = frozenset({"unreachable", "rate_limited", "provider_error"})
PAUSES: tuple[float, ...] = (15, 60, 240)
_TICK = 2.0


class Stop(Exception):
    """The run can't go on, for a reason that is no verdict on either release."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Item:
    question_id: str
    unit_id: str
    groups: tuple[str, ...]
    accepted: bool
    generated: bool
    text: str
    as_of: str | None
    key: AnswerKey
    askers: tuple[str, ...]
    """The access groups the question is asked as, as the asker knows them."""
    gold: Mapping[Role, Gold | None]
    """None: the evidence quote is not in that release's text, so the question counts as failed."""


@dataclass(frozen=True)
class Reply:
    """What was stored about one answer."""

    trace: Mapping[str, Any]
    answer: str
    tries: int = 1
    """How many stored tries of this question led here, since the run last started or continued."""


@dataclass(frozen=True)
class Result:
    question_id: str
    unit_id: str
    order: int
    role: Role
    trace_id: str
    scores: Mapping[str, float | None]
    groups: tuple[str, ...]
    failed: str | None
    lost_at: str | None


class Asker(Protocol):
    async def ask(self, item: Item, role: Role) -> Reply:
        """The stored record of this question's answer, asked for if there is none. A stored try
        that only says the models were unavailable is returned as it is, never asked past."""
        ...

    async def again(self, item: Item, role: Role) -> Reply:
        """One more try, after a pause. Only ever called for a try that got no answer."""
        ...


class Store(Protocol):
    async def results(self) -> list[Result]: ...
    async def save(self, result: Result) -> None: ...
    async def look(
        self, decision: dict[str, Any] | None, results: Sequence[Result], *, interrupted: bool = False
    ) -> dict[str, Any] | None:
        """A batch is done, or the run was interrupted: keep the gate's decision (none for a
        single release) and report. An interruption's decision must not stand in for a later look.

        Returns the decision that stands, which is an earlier one if this look was already saved.
        """
        ...

    async def checks(self, results: Sequence[Result]) -> Mapping[str, str]:
        """The state of every hard check the store can run, over what is stored by now."""
        ...

    async def progress(self, done: int, total: int, stage: str) -> None: ...
    async def stopped(self) -> str | None:
        """Why the run must not go on, if it must not."""
        ...


@dataclass(frozen=True)
class Plan:
    run_id: str
    config: Mapping[str, Any]
    items: Sequence[Item]
    roles: tuple[Role, ...]
    hard_checks: dict[str, str] = field(default_factory=dict)
    """Kept up to date from the store while the run goes."""

    def units(self) -> list[list[Item]]:
        """The units this run may ask, in the order the gate takes them (gate.md)."""
        found: dict[str, list[Item]] = {}
        for item in sorted(self.items, key=lambda i: i.question_id):
            found.setdefault(item.unit_id, []).append(item)
        order = unit_order(self.config["seed"], found)
        return [found[u] for u in order[: self.config["max_units"]]]


@dataclass(frozen=True)
class Ended:
    state: Literal["complete", "incomplete"]
    reason: str | None
    decision: dict[str, Any] | None


def unavailable(trace: Mapping[str, Any]) -> list[str]:
    """The codes that say this try got no answer because a model could not be used."""
    return [
        code
        for stage in trace["stages"]
        # A stage that did not fail has no code at all. And an answer that began and then broke
        # off is a broken answer, whatever broke it.
        if (code := stage.get("error_code")) in UNAVAILABLE
        and not (stage["name"] == "generate" and trace["outcome"] == "incomplete")
    ]


def _passing(reply: Reply) -> bool:
    """Whether the try failed only in ways that may pass by themselves."""
    codes = set(unavailable(reply.trace))
    return bool(codes) and codes <= PASSING


def classify(trace: Mapping[str, Any]) -> str | None:
    """Why the answer counts as a failure, or None. Raises `Stop` when it says nothing."""
    if codes := unavailable(trace):
        raise Stop("over_budget" if "over_budget" in codes else "models_unavailable")
    if trace["outcome"] == "access_removed":
        raise Stop("access_removed")
    if trace["outcome"] in ("answered", "refused"):
        return None
    errors = [s["error_code"] for s in trace["stages"] if s.get("error_code")]
    return str(trace["error_code"] or (errors[-1] if errors else trace["outcome"]))


def mark(item: Item, role: Role, order: int, reply: Reply, budget_ms: int) -> Result:
    """Score one stored answer, and find the step that lost the evidence while both are at hand."""
    trace = parse_trace(reply.trace)
    failed = classify(reply.trace)
    gold = item.gold[role]
    lost_at: str | None = None
    score = 0.0
    if gold is None:
        failed = "evidence_not_found"
    else:
        card = score_answer(trace, gold, item.key, reply.answer, item.text, budget_ms)
        value = card.result(PRIMARY).value
        if failed is None and trace.outcome == "answered" and not reply.answer.strip():
            failed = "empty_answer"
        score = 0.0 if failed or value is None else value
        lost_at = _lost_at(Answered(item.unit_id, item.groups, trace, gold, card))
    return Result(
        item.question_id,
        item.unit_id,
        order,
        role,
        trace.trace_id,
        {PRIMARY: score, TIME: trace.total_us / 1000},
        item.groups,
        failed,
        lost_at,
    )


def gate_input(
    plan: Plan, results: Sequence[Result], state: Literal["running", "complete", "incomplete"]
) -> dict[str, Any]:
    found = {(r.question_id, r.role): r for r in results}

    def side(item: Item, role: Role) -> dict[str, Any] | None:
        result = found.get((item.question_id, role))
        if result is None:
            return None
        return {
            "score": result.scores[PRIMARY],
            "latency_ms": result.scores[TIME],
            "failed": result.failed,
            "human": None,
        }

    return {
        "config": dict(plan.config),
        "run": {
            "run_id": plan.run_id,
            "decision_id": str(uuid.uuid7()),
            "stage": "offline",
            "decided_at": datetime.now(UTC).isoformat(),
            "state": state,
            "judge_same_family": None,
        },
        "hard_checks": dict(plan.hard_checks),
        "questions": [
            {
                "question_id": i.question_id,
                "unit_id": i.unit_id,
                "groups": list(i.groups),
                "accepted": i.accepted,
                "live": side(i, "live"),
                "candidate": side(i, "candidate"),
            }
            for i in sorted(plan.items, key=lambda i: i.question_id)
        ],
    }


async def execute(
    plan: Plan, asker: Asker, store: Store, *, at_once: int = 1, pauses: Sequence[float] = PAUSES
) -> Ended:
    """Carry a run to its end. Safe to call again after a kill: saved results are not asked again.

    One question at a time unless told otherwise. Answers share one reranker, so a run that asks
    several at once slows its own answers down, and then measures that.
    """
    units = plan.units()
    order = {i.question_id: n for n, unit in enumerate(units) for i in unit}
    results = {(r.question_id, r.role): r for r in await store.results()}
    total = len(order) * len(plan.roles)
    step: int = plan.config["look_every"]
    stopped: list[str] = []
    broken: list[str] = []  # hard checks that failed: the run stops at once
    slots = asyncio.Semaphore(at_once)

    clock = asyncio.get_running_loop().time
    resume_at = 0.0
    troubled = 0  # questions being tried again: until they are answered, nothing else is sent
    calm = asyncio.Event()
    calm.set()

    async def check() -> None:
        plan.hard_checks.update(await store.checks(list(results.values())))
        broken[:] = sorted(c for c, state in plan.hard_checks.items() if state == "fail")

    async def pause() -> None:
        """Sit out a pause, keeping the job's lease and the stop button working."""
        while not stopped and (left := resume_at - clock()) > 0:
            await store.progress(len(results), total, "waiting")
            await asyncio.sleep(min(left, _TICK))
            if why := await store.stopped():
                stopped.append(why)

    async def try_again(item: Item, role: Role, reply: Reply) -> Reply:
        """Pause and ask again while the failure may pass and there is a pause left."""
        nonlocal resume_at, troubled
        troubled += 1
        calm.clear()
        try:
            while not stopped and _passing(reply) and reply.tries <= len(pauses):
                resume_at = max(resume_at, clock() + pauses[reply.tries - 1])
                await pause()
                if not stopped:
                    reply = await asker.again(item, role)
            return reply
        finally:
            troubled -= 1
            if not troubled:
                calm.set()

    async def one(item: Item, role: Role) -> None:
        try:
            if not calm.is_set():
                await calm.wait()
                if stopped:
                    return
            reply = await asker.ask(item, role)
            if _passing(reply) and reply.tries <= len(pauses):
                reply = await try_again(item, role, reply)
                if stopped:
                    return
            result = mark(item, role, order[item.question_id], reply, plan.config["latency_budget_ms"])
        except Stop as stop:
            stopped.append(stop.reason)
            return
        await store.save(result)
        results[item.question_id, role] = result
        await check()
        await store.progress(len(results), total, "asking")

    async def question(item: Item) -> None:
        async with slots:
            # Both releases answer side by side. Whatever was already sent is saved.
            if not stopped and (why := await store.stopped()):
                stopped.append(why)
            if not stopped and not broken:
                await asyncio.gather(
                    *(one(item, r) for r in plan.roles if (item.question_id, r) not in results)
                )

    def look(state: Literal["running", "complete", "incomplete"]) -> dict[str, Any] | None:
        if "candidate" not in plan.roles:
            return None
        return decide(gate_input(plan, list(results.values()), state))

    await check()
    decision: dict[str, Any] | None = None
    for start in range(0, len(units), step):
        batch = [i for unit in units[start : start + step] for i in unit]
        if broken:
            break
        # A batch that is already saved was looked at before the run was killed: look again,
        # which gives the same answer, so a decided run asks nothing more.
        if why := await store.stopped():
            stopped.append(why)
        else:
            await asyncio.gather(*(question(i) for i in batch))
        if stopped or broken:
            break
        await check()
        if broken:
            break
        decision = look("complete" if start + step >= len(units) else "running")
        decision = await store.look(decision, list(results.values()))
        if decision is not None and decision["decision"] in FINAL:
            return Ended("complete", None, decision)

    await check()
    # A failed check is a verdict of its own, whatever else ended the run.
    if broken:
        decision = look("running")
        decision = await store.look(decision, list(results.values()))
        if decision is None:
            return Ended("incomplete", "hard_check_failed", None)
        return Ended("complete", None, decision)
    if not stopped:
        return Ended("complete", None, decision)
    decision = look("incomplete")
    await store.look(decision, list(results.values()), interrupted=True)
    # A person's stop explains the refusals that follow it, so ask the store first.
    return Ended("incomplete", await store.stopped() or stopped[0], decision)
