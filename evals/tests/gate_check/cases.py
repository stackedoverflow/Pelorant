"""Small builders for gate inputs. All data here is made up for tests."""

from typing import Any

PASS = {"cross_tenant_leaks": "pass"}


def config(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema_version": 1,
        "mode": "improve",
        "primary_metric": "answer.correct",
        "margin_bp": 500,
        "critical_groups": [{"group": "unanswerable", "margin_bp": 500}],
        "max_units": 1000,
        "min_units": 100,
        "look_every": 100,
        "seed": 7,
        "latency_budget_ms": 1000,
        "latency_margin_bp": 500,
        "cost_budget_nano_per_answer": 1000,
        "label_share_bp": 2000,
        "hard_checks": ["cross_tenant_leaks"],
    }
    return base | changes


def side(score: float | None, **changes: Any) -> dict[str, Any]:
    return {"score": score, "latency_ms": 500, "failed": None, "human": None} | changes


def question(i: int, live: Any, candidate: Any, **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "question_id": f"q-{i:04d}",
        "unit_id": None,
        "groups": ["unanswerable"] if i % 3 == 0 else [],
        "accepted": True,
        "live": side(live) if isinstance(live, int | float) else live,
        "candidate": side(candidate) if isinstance(candidate, int | float) else candidate,
    }
    return base | changes


def data(
    questions: list[dict[str, Any]],
    *,
    cfg: dict[str, Any] | None = None,
    state: str = "complete",
    hard_checks: dict[str, str] | None = None,
    **run: Any,
) -> dict[str, Any]:
    return {
        "config": cfg if cfg is not None else config(),
        "run": {
            "run_id": "run-1",
            "decision_id": "decision-1",
            "stage": "offline",
            "decided_at": "2026-12-25T10:00:00Z",
            "state": state,
            "judge_same_family": None,
        }
        | run,
        "hard_checks": PASS if hard_checks is None else hard_checks,
        "questions": questions,
    }


def better(n: int = 300) -> list[dict[str, Any]]:
    """The candidate fixes half of the questions and breaks none."""
    return [question(i, i % 2, 1) for i in range(n)]
