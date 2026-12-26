"""Builds `gate_input` records whose units enter the gate in the order a test writes them."""

from collections.abc import Sequence
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest
from pelorant_evals.gate import decide
from pelorant_evals.gate.order import label_bucket, unit_order

SEED = 7
WIN, LOSS, TIE_RIGHT = (0.0, 1.0), (1.0, 0.0), (1.0, 1.0)


@dataclass(frozen=True)
class Q:
    """One question. `missing` names a release that has no result yet."""

    live: float | None = 1.0
    candidate: float | None = 1.0
    groups: tuple[str, ...] = ()
    accepted: bool = True
    ms: tuple[float | None, float | None] = (100, 100)
    failed: tuple[str | None, str | None] = (None, None)
    human: tuple[float | None, float | None] = (None, None)
    missing: tuple[str, ...] = ()


def config(**changes: Any) -> dict[str, Any]:
    base = {
        "schema_version": 1,
        "mode": "improve",
        "primary_metric": "answer.correct",
        "margin_bp": 500,
        "critical_groups": [],
        "max_units": 10_000,
        "min_units": 100,
        "look_every": 100,
        "seed": SEED,
        "latency_budget_ms": 1000,
        "latency_margin_bp": 500,
        "cost_budget_nano_per_answer": 0,
        "label_share_bp": 0,
        "hard_checks": [],
    }
    return {**base, **changes}


def names_in_order(count: int, seed: int = SEED) -> list[str]:
    return unit_order(seed, [f"u{i:05d}" for i in range(count)])


def labelled(name: str, share_bp: int = 2000) -> bool:
    return label_bucket(SEED, name) < share_bp


def gate_input(
    units: Sequence[Any],
    *,
    state: str = "complete",
    same_family: bool | None = None,
    hard_checks: dict[str, str] | None = None,
    required: Sequence[str] = (),
    **settings: Any,
) -> dict[str, Any]:
    """Each unit is a `(live, candidate)` pair, a `Q`, or a list of `Q`."""
    cfg = config(hard_checks=list(required), **settings)
    questions = []
    for unit, spec in zip(names_in_order(len(units), cfg["seed"]), units, strict=True):
        if isinstance(spec, Q):
            rows = [spec]
        elif isinstance(spec, tuple):
            rows = [Q(spec[0], spec[1])]
        else:
            rows = list(spec)
        for number, q in enumerate(rows):
            sides: dict[str, Any] = {}
            for i, role in enumerate(("live", "candidate")):
                sides[role] = (
                    None
                    if role in q.missing
                    else {
                        "score": (q.live, q.candidate)[i],
                        "latency_ms": q.ms[i],
                        "failed": q.failed[i],
                        "human": q.human[i],
                    }
                )
            questions.append(
                {
                    "question_id": f"{unit}-{number}",
                    "unit_id": unit,
                    "groups": list(q.groups),
                    "accepted": q.accepted,
                    **sides,
                }
            )
    return {
        "config": cfg,
        "run": {
            "run_id": "run-1",
            "decision_id": "decision-1",
            "stage": "offline",
            "decided_at": "2026-12-25T00:00:00+00:00",
            "state": state,
            "judge_same_family": same_family,
        },
        "hard_checks": hard_checks or {},
        "questions": questions,
    }


@dataclass
class Decided:
    input: dict[str, Any]
    record: dict[str, Any]

    @property
    def outcome(self) -> tuple[str, int, int]:
        return self.record["decision"], self.record["look"], self.record["units"]

    def reason(self, code: str, group: str | None = None) -> dict[str, Any]:
        found: list[dict[str, Any]] = [
            r for r in self.record["reasons"] if r["code"] == code and r.get("group") == group
        ]
        assert len(found) == 1, (code, group, found)
        return found[0]

    def interval(self, series: str, group: str | None = None, look: int = -1) -> dict[str, Any]:
        found: list[dict[str, Any]] = [
            i
            for i in self.record["looks"][look]["intervals"]
            if i["series"] == series and i.get("group") == group
        ]
        assert len(found) == 1
        return found[0]


def run(units: Sequence[Any], **options: Any) -> Decided:
    built = gate_input(units, **options)
    return Decided(built, decide(built))


@pytest.fixture
def helpers() -> SimpleNamespace:
    """The builders above, handed to tests without importing conftest."""
    return SimpleNamespace(
        Q=Q,
        run=run,
        gate_input=gate_input,
        config=config,
        names=names_in_order,
        labelled=labelled,
        WIN=WIN,
        LOSS=LOSS,
        TIE_RIGHT=TIE_RIGHT,
    )
