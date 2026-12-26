"""The run loop's rules on records made by hand: what is a failure, what stops a run, and that a
saved result is never asked for again."""

from collections.abc import Sequence
from typing import Any

import pytest
from pelorant_evals.run import Item, Plan, Stop, classify, default_config, set_version
from pelorant_evals.run.runner import Reply, Result, Role, execute


def trace(outcome: str = "answered", error: str | None = None, **stages: str | None) -> dict[str, Any]:
    named = stages or {"generate": None}
    return {
        "outcome": outcome,
        "error_code": error,
        "stages": [{"name": name, "error_code": code} for name, code in named.items()],
    }


@pytest.mark.parametrize(
    ("record", "failed"),
    [
        (trace(), None),
        (trace("refused"), None),
        (trace("error", "deadline", generate="deadline"), "deadline"),
        (trace("error", "internal"), "internal"),
        (trace("error", "models_unavailable", generate="empty_answer"), "models_unavailable"),
        (trace("incomplete", generate="provider_error"), "provider_error"),
        (trace("incomplete", generate="broken_stream"), "broken_stream"),
        # A search that fell back because it was slow is how the release behaves.
        (trace("answered", embed="deadline", generate=None), None),
    ],
)
def test_a_timeout_an_error_and_a_broken_answer_are_wrong(record: dict[str, Any], failed: str | None) -> None:
    assert classify(record) == failed


@pytest.mark.parametrize(
    ("record", "reason"),
    [
        (trace("error", "models_unavailable", generate="provider_error"), "models_unavailable"),
        (trace("error", "models_unavailable", embed="unreachable"), "models_unavailable"),
        (trace("answered", rerank="over_budget", generate=None), "over_budget"),
        (trace("error", "models_unavailable", generate="over_budget"), "over_budget"),
        (trace("answered", rerank="model_mismatch", generate=None), "models_unavailable"),
        (trace("answered", rerank="paid_calls_off", generate=None), "models_unavailable"),
        (trace("access_removed"), "access_removed"),
    ],
)
def test_an_outage_or_the_spending_limit_stops_the_run(record: dict[str, Any], reason: str) -> None:
    with pytest.raises(Stop) as stopped:
        classify(record)
    assert stopped.value.reason == reason


def test_the_version_follows_the_questions_and_not_their_order() -> None:
    a, b = {"question_id": "a", "text": "é"}, {"question_id": "b", "text": "x"}
    assert set_version([a, b])[0] == set_version([b, a])[0]
    assert set_version([a, b])[0] == set_version([{**a, "text": "é"}, b])[0]
    assert set_version([a, b])[0] != set_version([{**a, "text": "e"}, b])[0]


def test_only_critical_groups_the_set_holds_are_locked_and_max_units_never_exceeds_it() -> None:
    config = default_config(["lookup", "unanswerable"], 7, 1, None)
    assert [g["group"] for g in config["critical_groups"]] == ["unanswerable"]
    assert config["max_units"] == 7
    assert default_config([], 7, 1, 3)["max_units"] == 3


class _Store:
    def __init__(self, saved: list[Result]) -> None:
        self.saved = saved
        self.why: str | None = None

    async def results(self) -> list[Result]:
        return list(self.saved)

    async def save(self, result: Result) -> None:
        self.saved.append(result)

    async def look(
        self, decision: dict[str, Any] | None, results: Sequence[Result], *, interrupted: bool = False
    ) -> dict[str, Any] | None:
        return decision

    async def checks(self, results: Sequence[Result]) -> dict[str, str]:
        return {}

    async def progress(self, done: int, total: int, stage: str) -> None:
        pass

    async def stopped(self) -> str | None:
        return self.why


class _Asker:
    def __init__(self) -> None:
        self.asked: list[tuple[str, Role]] = []

    async def ask(self, item: Item, role: Role) -> Reply:
        self.asked.append((item.question_id, role))
        raise Stop("gateway_unavailable")

    async def again(self, item: Item, role: Role) -> Reply:
        raise AssertionError("nothing to try again")


async def test_saved_results_are_not_asked_again_and_a_stop_asks_nothing() -> None:
    config = default_config([], 2, 1, None)
    items = [
        Item(q, q, (), False, True, "?", None, None, (), {"live": None})  # type: ignore[arg-type]
        for q in ("a", "b")
    ]
    plan = Plan("r", config, items, ("live",))
    done = [Result(q, q, 0, "live", "t", {"answer.correct": 0.0}, (), None, None) for q in ("a", "b")]
    asker = _Asker()
    assert (await execute(plan, asker, _Store(done))).state == "complete"
    assert asker.asked == []
    store = _Store([])
    store.why = "stopped"
    ended = await execute(plan, asker, store)
    assert (ended.state, ended.reason, asker.asked) == ("incomplete", "stopped", [])
