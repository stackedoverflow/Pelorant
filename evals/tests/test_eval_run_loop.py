"""Whole runs against an asker and a store held in memory: no services. The records are made by
hand, so which answers are right is chosen by each test and nothing here measures any model."""

import asyncio
import json
import math
import random
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest
from jsonschema.validators import validator_for
from pelorant_evals import gate_check
from pelorant_evals.metrics import Gold, parse_key
from pelorant_evals.run import Ended, Item, Plan, Stop, build, default_config, execute
from pelorant_evals.run.runner import Reply, Result, Role

SCHEMA = json.loads((Path(__file__).parents[2] / "contracts" / "records.schema.json").read_text("utf-8"))
ROLES: tuple[Role, ...] = ("live", "candidate")
RIGHT, WRONG, SLOW, BROKEN, DOWN = "right", "wrong", "slow", "broken", "down"
How = Callable[[str, Role], str]


def raw_trace(**changed: Any) -> dict[str, Any]:
    """A stored trace with what a run reads: two seconds long, no passages, no model calls."""
    stage = {
        "name": "generate", "status": "ok", "start_us": 0, "duration_us": 10, "out_count": None, "cost_nano": 0,
    }  # fmt: skip
    return {
        "session_id": "s", "kind": "eval", "traffic": "simulated", "started_at": "2026-01-01T00:00:00Z",
        "used": {"release_id": "r", "token_budget": 1000, "threshold": 0}, "calls": [], "cost_nano": 0,
        "total_us": 2_000_000, "upstream_wait_us": None, "first_token_us": None, "outcome": "answered",
        "error_code": None, "degraded": [], "stages": [stage], "passages": [], "claims": [], "complete": True,
        "answer": {"text_ref": "sha", "finish": "stop", "tokens": 5, "lead_missing": False}, "missing": [],
        **changed,
    }  # fmt: skip


def item(number: int, group: str = "lookup", unit: str | None = None, accepted: bool = True) -> Item:
    name = f"q{number:03}"
    refusal = group == "unanswerable"
    key = {"type": "refusal", "reason": "not_in_sources"} if refusal else {"type": "number", "value": "18"}
    gold = Gold(question_id=name, answerable=not refusal, evidence=())
    return Item(
        name, unit or name, (group,), accepted, True, "How many weeks?", None, parse_key(key), ("g",),
        {"live": gold, "candidate": gold},
    )  # fmt: skip


def plan(
    items: Sequence[Item], *, seed: int = 1, look_every: int = 100, max_units: int | None = None
) -> Plan:
    units = len({i.unit_id for i in items})
    config = default_config([g for i in items for g in i.groups], units, seed, max_units)
    config["look_every"] = look_every
    return Plan(str(uuid7()), config, items, ROLES, dict.fromkeys(config["hard_checks"], "not_run"))


class Memory:
    """The stored records and the saved results. It outlives a run that dies, as a database does."""

    def __init__(self, how: How) -> None:
        self.how = how
        self.records: dict[tuple[str, Role], Reply] = {}
        self.asked: Counter[tuple[str, Role]] = Counter()
        self.saved: dict[tuple[str, Role], Result] = {}
        self.why: str | None = None
        self.looks: dict[int, tuple[str, int]] = {}
        self.stages: list[str] = []
        self.die_after: int | None = None
        self.broke: dict[str, int] = {}
        """Hard checks that fail once this many results are saved."""

    async def ask(self, item: Item, role: Role) -> Reply:
        side = (item.question_id, role)
        if side not in self.records:  # the asker's promise: a stored record is never asked for again
            self.asked[side] += 1
            self.records[side] = self._answer(item, role)
        return self.records[side]

    async def again(self, item: Item, role: Role) -> Reply:
        raise AssertionError("these records say nothing that may pass")

    def _answer(self, item: Item, role: Role) -> Reply:
        how = self.how(item.question_id, role)
        refusal = "unanswerable" in item.groups
        trace = raw_trace(trace_id=str(uuid7()), question_id=item.question_id, role=role)
        answer = "18" if how == RIGHT else "7"
        if refusal and how == RIGHT:
            trace |= {"outcome": "refused", "answer": None}
            answer = ""
        if how == SLOW:
            trace |= {"outcome": "error", "error_code": "deadline", "answer": None}
        if how == BROKEN:
            trace |= {"outcome": "incomplete"}
        if how == DOWN:
            trace |= {"outcome": "error", "error_code": "models_unavailable", "answer": None}
        if how == DOWN:  # a stored stage carries a code only when it failed
            trace["stages"] = [{**trace["stages"][0], "error_code": "provider_auth"}]
        return Reply(trace, answer)

    async def results(self) -> list[Result]:
        return list(self.saved.values())

    async def save(self, result: Result) -> None:
        if self.die_after is not None and len(self.saved) >= self.die_after:
            raise _Died  # the process is gone: the record is stored, the result is not
        self.saved[result.question_id, result.role] = result

    async def checks(self, results: Sequence[Result]) -> dict[str, str]:
        return {check: "fail" for check, after in self.broke.items() if len(self.saved) >= after}

    async def look(
        self, decision: dict[str, Any] | None, results: Sequence[Result], *, interrupted: bool = False
    ) -> dict[str, Any] | None:
        if decision is not None and not interrupted:
            self.looks.setdefault(decision["look"], (decision["decision"], decision["units"]))
        return decision

    async def progress(self, done: int, total: int, stage: str) -> None:
        self.stages.append(stage)

    async def stopped(self) -> str | None:
        return self.why


class _Died(Exception):
    pass


async def run(p: Plan, how: How, at_once: int = 1) -> tuple[Ended, Memory]:
    memory = Memory(how)
    return await execute(p, memory, memory, at_once=at_once), memory


def reference(p: Plan, how: How) -> dict[str, Any]:
    """The other gate, given every answer at once, the ones a stopped run never asked for too."""

    def side(name: str, role: Role) -> dict[str, Any]:
        found = how(name, role)
        failed = {SLOW: "deadline", BROKEN: "incomplete"}.get(found)
        return {"score": float(found == RIGHT), "latency_ms": 2000.0, "failed": failed, "human": None}

    return gate_check.decide(
        {
            "config": dict(p.config),
            "run": {
                "run_id": p.run_id, "decision_id": str(uuid7()), "stage": "offline",
                "decided_at": "2026-01-01T00:00:00Z", "state": "complete", "judge_same_family": None,
            },
            "hard_checks": dict(p.hard_checks),
            "questions": [
                {"question_id": i.question_id, "unit_id": i.unit_id, "groups": list(i.groups), "accepted": i.accepted,
                 "live": side(i.question_id, "live"), "candidate": side(i.question_id, "candidate")}
                for i in sorted(p.items, key=lambda i: i.question_id)
            ],
        }
    )  # fmt: skip


def by_chance(seed: int, live: float, candidate: float) -> How:
    def how(name: str, role: Role) -> str:
        r = random.Random(f"{seed}:{name}:{role}")
        if r.random() < (live if role == "live" else candidate):
            return RIGHT
        return r.choice((WRONG, WRONG, SLOW, BROKEN))

    return how


@pytest.mark.parametrize(
    ("seed", "live", "candidate"),
    [(1, 0.9, 0.3), (2, 0.8, 0.55), (3, 0.6, 0.6), (4, 0.3, 0.9), (5, 0.95, 0.8), (6, 1.0, 0.0)],
)
async def test_a_run_stops_at_the_same_look_as_the_reference_gate(
    seed: int, live: float, candidate: float
) -> None:
    items = [item(n, "unanswerable" if n % 4 == 0 else "lookup", f"u{n // 2:03}") for n in range(600)]
    p = plan(items, seed=seed, look_every=40)
    how = by_chance(seed, live, candidate)
    ended, memory = await run(p, how)
    expected = reference(p, how)
    assert ended.decision is not None
    for part in ("decision", "look", "units"):
        assert ended.decision[part] == expected[part], part
    order = gate_check.unit_order(seed, {i.unit_id for i in items})
    wanted = {(i.question_id, r) for i in items if i.unit_id in order[: expected["units"]] for r in ROLES}
    assert set(memory.asked) == wanted, "asked past the look that decided, or out of order"
    assert set(memory.asked.values()) == {1}


async def test_some_of_those_runs_really_do_stop_early() -> None:
    """So the test above isn't only about runs that ask everything."""
    ended, memory = await run(plan([item(n) for n in range(400)], look_every=40), by_chance(1, 0.9, 0.2))
    assert ended.decision is not None
    assert (ended.state, ended.decision["decision"]) == ("complete", "roll_back")
    assert len(memory.asked) < 800


async def test_questions_nobody_has_accepted_hold_the_release_and_never_stop_the_run_early() -> None:
    ended, memory = await run(
        plan([item(n, accepted=False) for n in range(200)], look_every=40), by_chance(1, 1, 0)
    )
    assert ended.decision is not None
    assert (ended.decision["decision"], len(memory.asked)) == ("hold", 400)


async def test_max_units_is_the_most_that_is_asked() -> None:
    items = [item(n) for n in range(50)]
    ended, memory = await run(plan(items, look_every=10, max_units=25), by_chance(1, 0.5, 0.5))
    assert (ended.state, len(memory.asked)) == ("complete", 50)
    assert ended.decision is not None
    assert ended.decision["decision"] == "inconclusive"


@pytest.mark.parametrize("die_after", [0, 7, 40, 41, 99])
async def test_a_run_that_dies_carries_on_without_asking_again(die_after: int) -> None:
    p = plan([item(n) for n in range(60)], look_every=20)
    how = by_chance(2, 0.7, 0.7)
    memory = Memory(how)
    memory.die_after = die_after
    with pytest.raises((_Died, ExceptionGroup)):
        await execute(p, memory, memory)
    memory.die_after = None
    ended = await execute(p, memory, memory)
    assert (ended.state, len(memory.saved), set(memory.asked.values())) == ("complete", 120, {1})
    whole, _ = await run(p, how)
    assert ended.decision is not None
    assert whole.decision is not None
    assert [ended.decision[k] for k in ("decision", "units", "looks")] == [
        whole.decision[k] for k in ("decision", "units", "looks")
    ]


async def test_an_outage_midway_keeps_what_was_answered_and_counts_nothing_against_anyone() -> None:
    p = plan([item(n) for n in range(100)])
    order = gate_check.unit_order(1, {i.unit_id for i in p.items})
    ended, memory = await run(p, lambda name, role: DOWN if name == order[30] else RIGHT, at_once=4)
    assert (ended.state, ended.reason) == ("incomplete", "models_unavailable")
    assert not any(q == order[30] for q, _ in memory.saved)
    assert all(r.failed is None for r in memory.saved.values())
    # Nothing is started after the outage is seen; what was already on its way is kept.
    assert len(memory.asked) <= 2 * (30 + 4)
    assert ended.decision is not None
    assert ended.decision["decision"] == "hold"
    # Answers saved beyond the gap were never looked at, so the report leaves them out as the gate does.
    replies = {reply.trace["trace_id"]: reply for reply in memory.records.values()}
    report = build(p, list(memory.saved.values()), replies, ended.decision)
    assert len(memory.saved) > 2 * ended.decision["units"], (
        "nothing was saved past the gap, so this proves nothing"
    )
    assert report["rows"][0]["units"] == ended.decision["units"] == 30


async def test_a_stop_is_the_reason_even_when_it_first_shows_as_a_refusal() -> None:
    p = plan([item(n) for n in range(20)])
    memory = Memory(by_chance(1, 1, 1))
    ask = memory.ask

    async def refused_once_stopped(asked: Item, role: Role) -> Reply:
        if len(memory.saved) >= 6:
            memory.why = "stopped"
            raise Stop("access_lost")
        return await ask(asked, role)

    memory.ask = refused_once_stopped  # type: ignore[method-assign,assignment]
    ended = await execute(p, memory, memory)
    assert (ended.state, ended.reason) == ("incomplete", "stopped")


# A passing failure: waited out, asked again, and never a verdict


class Flaky(Memory):
    """Answers only after some tries of a question that only say the provider failed."""

    def __init__(self, how: How, failing: dict[tuple[str, Role], int], code: str = "provider_error") -> None:
        super().__init__(how)
        self.failing, self.code = failing, code
        self.tries: Counter[tuple[str, Role]] = Counter()
        self.log: list[tuple[str, Role, float]] = []
        self.hold = 0.0

    def _try(self, item: Item, role: Role) -> Reply:
        side = (item.question_id, role)
        self.tries[side] += 1
        self.log.append((*side, asyncio.get_running_loop().time()))
        if self.tries[side] <= self.failing.get(side, 0):
            trace = self._answer(item, role).trace
            stages = [{**trace["stages"][0], "error_code": self.code}]
            trace = {**trace, "outcome": "error", "stages": stages, "answer": None}
            return Reply(trace, "", self.tries[side])
        self.records[side] = replace(self._answer(item, role), tries=self.tries[side])
        self.asked[side] += 1
        return self.records[side]

    async def ask(self, item: Item, role: Role) -> Reply:
        return self.records.get((item.question_id, role)) or self._try(item, role)

    async def again(self, item: Item, role: Role) -> Reply:
        assert (item.question_id, role) not in self.records, "asked again after an answer"
        return self._try(item, role)


PAUSES = (0.05, 0.1, 0.2)


async def test_a_passing_failure_pauses_the_whole_run_and_asks_only_that_side_again() -> None:
    p = plan([item(n) for n in range(12)], look_every=12)
    order = gate_check.unit_order(1, {i.unit_id for i in p.items})
    memory = Flaky(by_chance(1, 1, 1), {(order[2], "candidate"): 3})
    ended = await execute(p, memory, memory, at_once=2, pauses=PAUSES)
    assert (ended.state, len(memory.saved)) == ("complete", 24)
    assert all(r.failed is None for r in memory.saved.values())
    tries = [t for q, r, t in memory.log if (q, r) == (order[2], "candidate")]
    assert [round(b - a, 2) >= want for a, b, want in zip(tries[:-1], tries[1:], PAUSES, strict=True)] == [
        True
    ] * 3
    assert memory.tries[order[2], "live"] == 1
    # Nothing new was started while it paused.
    assert not [
        (q, r) for q, r, t in memory.log if tries[0] < t < tries[-1] and q not in (order[2], order[3])
    ]
    assert "waiting" in memory.stages


async def test_a_failure_that_outlasts_the_pauses_stops_the_run() -> None:
    p = plan([item(n) for n in range(6)])
    memory = Flaky(by_chance(1, 1, 1), {("q000", "live"): 99}, "unreachable")
    ended = await execute(p, memory, memory, pauses=PAUSES)
    assert (ended.state, ended.reason) == ("incomplete", "models_unavailable")
    assert memory.tries["q000", "live"] == 4
    assert ("q000", "live") not in memory.saved


@pytest.mark.parametrize("code", ["over_budget", "paid_calls_off", "provider_auth", "model_mismatch"])
async def test_a_failure_that_cannot_pass_by_itself_is_not_tried_again(code: str) -> None:
    p = plan([item(n) for n in range(6)])
    memory = Flaky(by_chance(1, 1, 1), {("q000", "live"): 99}, code)
    ended = await execute(p, memory, memory, pauses=PAUSES)
    assert ended.state == "incomplete"
    assert memory.tries["q000", "live"] == 1
    assert "waiting" not in memory.stages


async def test_tries_already_stored_count_after_a_kill_in_a_pause() -> None:
    p = plan([item(n) for n in range(4)])
    memory = Flaky(by_chance(1, 1, 1), {("q000", "live"): 99})
    stored = [memory._try(p.items[0], "live") for _ in range(3)][-1]
    ask = memory.ask

    async def resumed(asked: Item, role: Role) -> Reply:
        return stored if (asked.question_id, role) == ("q000", "live") else await ask(asked, role)

    memory.ask = resumed  # type: ignore[method-assign,assignment]
    ended = await execute(p, memory, memory, pauses=PAUSES)
    assert ended.state == "incomplete"
    # One pause was left, so one more try: not three.
    assert memory.tries["q000", "live"] == 4


async def test_a_person_can_stop_a_run_during_a_pause() -> None:
    p = plan([item(n) for n in range(6)])
    memory = Flaky(by_chance(1, 1, 1), {("q000", "live"): 99})

    async def press() -> None:
        while "waiting" not in memory.stages:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
        memory.why = "stopped"

    async with asyncio.timeout(10):
        pressing = asyncio.create_task(press())
        ended = await execute(p, memory, memory, pauses=(3600, 3600, 3600))
        await pressing
    assert (ended.state, ended.reason) == ("incomplete", "stopped")


@pytest.mark.parametrize(("seed", "broke_at"), [(1, 0), (2, 37), (3, 40), (4, 95)])
async def test_a_run_interrupted_and_continued_ends_as_one_never_interrupted(
    seed: int, broke_at: int
) -> None:
    p = plan([item(n) for n in range(200)], seed=seed, look_every=20)
    how = by_chance(seed, 0.7, 0.75)
    order = gate_check.unit_order(seed, {i.unit_id for i in p.items})
    whole, straight = await run(p, how)
    memory = Flaky(how, {(order[broke_at], "candidate"): 1}, "over_budget")
    first = await execute(p, memory, memory)
    assert first.state == "incomplete"
    before = dict(memory.looks)
    ended = await execute(p, memory, memory)
    assert ended.state == "complete"
    assert ended.decision is not None
    assert whole.decision is not None
    for part in ("decision", "units", "look", "looks"):
        assert ended.decision[part] == whole.decision[part], part
    assert memory.looks == straight.looks
    assert before.items() <= memory.looks.items()
    assert set(memory.asked.values()) == {1}


def close(found: float | None, expected: float | None) -> None:
    assert (found is None) == (expected is None), (found, expected)
    if found is not None and expected is not None:
        assert math.isclose(found, expected, abs_tol=1e-9), (found, expected)


@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_the_report_matches_one_worked_out_separately(seed: int) -> None:
    groups = ("lookup", "lookup", "unanswerable", "numeric", "access_restricted")
    # Uneven units, and one group small enough to be "too few".
    items = [item(n, "comparison" if n < 9 else groups[n % 5], f"u{n // (1 + n % 3):03}") for n in range(330)]
    p = plan(items, seed=seed, look_every=50)
    how = by_chance(seed, 0.6, 0.75)
    ended, memory = await run(p, how)
    assert ended.decision is not None
    replies = {reply.trace["trace_id"]: reply for reply in memory.records.values()}
    report = build(p, list(memory.saved.values()), replies, ended.decision)
    used_units = gate_check.unit_order(seed, {i.unit_id for i in items})[: ended.decision["units"]]
    used = [i for i in items if i.unit_id in used_units]
    right = {(i.question_id, r): float(how(i.question_id, r) == RIGHT) for i in used for r in ROLES}
    look = reference(p, how)["looks"][ended.decision["look"] - 1]
    intervals = {(x["series"], x.get("group")): x for x in look["intervals"]}
    assert {r["group"] for r in report["rows"]} == {"all", *(g for i in used for g in i.groups)}
    for row in report["rows"]:
        mine = [i for i in used if row["group"] == "all" or row["group"] in i.groups]
        by_unit: dict[str, list[float]] = {}
        for i in mine:
            by_unit.setdefault(i.unit_id, []).append(
                right[i.question_id, "candidate"] - right[i.question_id, "live"]
            )
        deltas = [sum(v) / len(v) for v in by_unit.values()]
        assert (row["questions"], row["units"]) == (len(mine), len(by_unit))
        close(row["live"], sum(right[i.question_id, "live"] for i in mine) / len(mine))
        close(row["candidate"], sum(right[i.question_id, "candidate"] for i in mine) / len(mine))
        close(row["change"], sum(deltas) / len(deltas))
        if len(mine) < 30:
            assert (row["state"], row["lower"], row["upper"]) == ("too_few", None, None)
            continue
        key = ("primary", None) if row["group"] == "all" else ("group", row["group"])
        if key in intervals:
            lower, upper = intervals[key]["lower"], intervals[key]["upper"]
        else:
            lower, upper = gate_check.interval(deltas)
        close(row["lower"], lower)
        close(row["upper"], upper)
    pairs = Counter((right[i.question_id, "live"], right[i.question_id, "candidate"]) for i in used)
    assert report["questions_changed"] == {
        "fixed": pairs[0.0, 1.0], "introduced": pairs[1.0, 0.0],
        "still_failing": pairs[0.0, 0.0], "still_right": pairs[1.0, 1.0],
    }  # fmt: skip
    speed = {s["unit"]: s for s in report["speed_cost"]}
    assert (speed["ms"]["live"], speed["nano_usd"]["candidate"], speed["tokens"]["live"]) == (
        2000.0,
        0.0,
        0.0,
    )
    on_time = sum(how(i.question_id, "live") not in (SLOW, BROKEN) for i in used) / len(used)
    close(report["on_time"]["live"], on_time)
    close(report["on_time"]["change"], intervals["latency", None]["mean"])
    correct = next(m for m in report["stage_metrics"]["candidate"] if m["metric"] == "answer.correct")
    by_used_unit = [[right[i.question_id, "candidate"] for i in used if i.unit_id == u] for u in used_units]
    close(correct["value"], sum(sum(v) / len(v) for v in by_used_unit) / len(used_units))
    for name in ("rows", "stage_metrics", "questions_changed", "speed_cost", "on_time"):
        schema = {**SCHEMA["$defs"]["report"]["properties"][name], "$defs": SCHEMA["$defs"]}
        validator_for(SCHEMA)(schema).validate(report[name])


@pytest.mark.parametrize("after", [0, 7])
async def test_a_failed_hard_check_stops_the_run_before_the_first_look(after: int) -> None:
    memory = Memory(lambda q, role: RIGHT)
    memory.broke = {"isolation": after}
    made = plan([item(n) for n in range(40)])
    ended = await execute(made, memory, memory)
    assert ended.state == "complete"
    assert ended.decision is not None
    assert ended.decision["decision"] == "roll_back"
    assert made.hard_checks["isolation"] == "fail"
    # It stops at once: nothing is asked after the result that showed the failure.
    assert len(memory.saved) <= after + 1


async def test_a_failed_check_in_a_single_run_stops_it_without_a_decision() -> None:
    memory = Memory(lambda q, role: RIGHT)
    memory.broke = {"invented_sources": 3}
    made = plan([item(n) for n in range(10)])
    single = Plan(made.run_id, made.config, made.items, ("live",), made.hard_checks)
    ended = await execute(single, memory, memory)
    assert (ended.state, ended.reason, ended.decision) == ("incomplete", "hard_check_failed", None)
    assert len(memory.saved) == 3
