"""Builds results files whose units enter the gate in the order a test writes them."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from assay_evals.gate.engine import Gate, Look, evaluate
from assay_evals.gate.inputs import RunInput
from assay_evals.gate.order import unit_order
from assay_evals.gate.record import build_record

SEED = 7
WHEN = datetime(2026, 12, 25, tzinfo=UTC)
WIN, LOSS, TIE_RIGHT, TIE_WRONG = (0.0, 1.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0)


@dataclass(frozen=True)
class Q:
    """One question: what each release scored. None means that release has no result."""

    live: float | None = 1.0
    candidate: float | None = 1.0
    groups: tuple[str, ...] = ()
    accepted: bool = True
    ms: tuple[int, int] = (100, 100)
    failed: tuple[str | None, str | None] = (None, None)
    human: tuple[float, float] | None = None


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


def run_input(
    units: Sequence[Q | Sequence[Q] | tuple[float, float]],
    *,
    state: str = "complete",
    judge: tuple[str, str] | None = None,
    hard_checks: dict[str, str] | None = None,
    hard_checks_required: Sequence[str] = (),
    **settings: Any,
) -> RunInput:
    cfg = config(hard_checks=list(hard_checks_required), **settings)
    metric = cfg["primary_metric"]
    names = unit_order(cfg["seed"], [f"u{i:05d}" for i in range(len(units))])
    questions, results, latency, human = [], [], {}, []
    for position, (unit, spec) in enumerate(zip(names, units, strict=True)):
        if isinstance(spec, Q):
            rows: Sequence[Q] = [spec]
        elif isinstance(spec[0], Q):
            rows = spec  # type: ignore[assignment]
        else:
            rows = [Q(spec[0], spec[1])]  # type: ignore[arg-type]
        for number, q in enumerate(rows):
            qid = f"{unit}-{number}"
            groups = list(q.groups)
            questions.append({"question_id": qid, "unit_id": unit, "groups": groups, "accepted": q.accepted})
            for side, role in enumerate(("live", "candidate")):
                score = q.live if side == 0 else q.candidate
                if score is None and q.failed[side] is None:
                    continue
                trace = f"{qid}-{role}"
                results.append(
                    {
                        "run_id": "run-1",
                        "question_id": qid,
                        "unit_id": unit,
                        "order": position,
                        "release_role": role,
                        "trace_id": trace,
                        "scores": {metric: score},
                        "groups": groups,
                        "failed": q.failed[side],
                    }
                )
                latency[trace] = q.ms[side]
                if q.human is not None:
                    human.append({"question_id": qid, "release_role": role, "score": q.human[side]})
    return RunInput.model_validate(
        {
            "schema_version": 1,
            "run_id": "run-1",
            "stage": "offline",
            "state": state,
            "config": cfg,
            "questions": questions,
            "results": results,
            "latency_ms": latency,
            "human_scores": human,
            "judge": None if judge is None else {"judge_family": judge[0], "answer_family": judge[1]},
            "hard_checks": [{"check": c, "state": s} for c, s in (hard_checks or {}).items()],
        }
    )


@dataclass
class Decided:
    run: RunInput
    gate: Gate
    look: Look

    def reason(self, code: str, group: str | None = None) -> Any:
        return next(r for r in self.look.reasons if r.code == code and r.group == group)

    def interval(self, scope: str, group: str | None = None) -> Any:
        return next(i for i in self.look.intervals if i.scope == scope and i.group == group)

    def record(self) -> dict[str, Any]:
        return build_record(self.gate, self.run, self.look, WHEN)


def decide(units: Sequence[Any], **options: Any) -> Decided:
    run = run_input(units, **options)
    gate, look = evaluate(run)
    return Decided(run, gate, look)


@pytest.fixture
def helpers() -> SimpleNamespace:
    """The builders above, handed to tests without importing conftest."""
    return SimpleNamespace(
        Q=Q,
        decide=decide,
        run_input=run_input,
        config=config,
        WHEN=WHEN,
        WIN=WIN,
        LOSS=LOSS,
        TIE_RIGHT=TIE_RIGHT,
        TIE_WRONG=TIE_WRONG,
    )
