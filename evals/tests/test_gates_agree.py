"""The two gates were written separately from contracts/gate.md. They must agree on everything.

Cases lean towards edges: tiny runs, ties, exact lines, missing results and labels, outages.
Set PELORANT_GATE_CASES to compare more, and PELORANT_GATE_SEED to compare different ones.
"""

import json
import os
import random
from pathlib import Path
from typing import Any

import pytest
from jsonschema.protocols import Validator
from jsonschema.validators import validator_for
from pelorant_evals.gate import decide as main_gate
from pelorant_evals.gate_check import decide as second_gate

SCHEMA = json.loads((Path(__file__).parents[2] / "contracts" / "records.schema.json").read_text())
CASES = int(os.environ.get("PELORANT_GATE_CASES", "240"))
SEED = int(os.environ.get("PELORANT_GATE_SEED", "1"))
BATCHES = 12


def _validator(name: str) -> Validator:
    return validator_for(SCHEMA)({"$ref": f"#/$defs/{name}", "$defs": SCHEMA["$defs"]})


def make_case(seed: int) -> dict[str, Any]:
    r = random.Random(seed)
    units = r.choice([0, 1, 2, 7, 40, 100, 101, 230, 400])
    metric = r.choice(
        ["answer.correct"] * 3 + ["refusal.wrong_refusal", "context.wasted_tokens", "answer.supported"]
    )
    judged = metric == "answer.supported"
    state = r.choice(["complete", "complete", "running", "incomplete"])
    groups = r.sample(["safety", "unanswerable", "tables"], r.choice([0, 1, 1, 2, 3]))
    quality = {"live": r.choice([0.0, 0.3, 0.6, 0.9, 1.0]), "candidate": r.choice([0.0, 0.3, 0.6, 0.9, 1.0])}
    slow = {"live": r.choice([0.0, 0.1]), "candidate": r.choice([0.0, 0.1, 0.9])}
    graded, gaps = r.random() < 0.3, r.choice([0, 0, 0, 0.004, 0.1])
    failing, unlabelled = r.choice([0, 0, 0.05, 0.5]), r.choice([0, 0, 0, 0.01])
    unaccepted, no_score = r.choice([0, 0, 0, 0.01]), r.choice([0, 0, 0.2, 1])
    ties = r.random() < 0.15
    budget = 5000

    def side(role: str, applies: bool) -> dict[str, Any] | None:
        if r.random() < gaps:
            return None
        score = r.random() ** (0.5 + 2 * (1 - quality[role])) if graded else float(r.random() < quality[role])
        human = float(r.random() < quality[role])
        late = r.random() < slow[role]
        took = r.choice([budget, budget + 1]) if r.random() < 0.05 else budget * (2 if late else 0.5)
        return {
            "score": score if applies else None,
            "latency_ms": None if r.random() < 0.02 else took,
            "failed": "timeout" if r.random() < failing else None,
            "human": human if judged and applies and r.random() >= unlabelled else None,
        }

    questions = []
    for unit in range(units):
        for i in range(r.choice([1, 1, 1, 2, 4])):
            applies = r.random() >= no_score
            live = side("live", applies)
            questions.append(
                {
                    "question_id": f"q{unit}-{i}",
                    "unit_id": f"u{unit}" if r.random() < 0.9 else None,
                    "groups": [g for g in groups if r.random() < r.choice([0.1, 0.5, 1])],
                    "accepted": r.random() >= unaccepted,
                    "live": live,
                    "candidate": live if ties else side("candidate", applies),
                }
            )
    r.shuffle(questions)
    listed = r.sample(["isolation", "deleted_content", "invented_sources"], r.choice([0, 1, 3]))
    checks = {c: "pass" for c in listed}
    if listed and r.random() < 0.2:
        checks[listed[0]] = r.choice(["fail", "not_run"])
    if r.random() < 0.05:
        checks["not_in_the_config"] = r.choice(["fail", "pass", "not_run"])
    if listed and r.random() < 0.05:
        del checks[listed[0]]
    return {
        "config": {
            "schema_version": 1,
            "mode": r.choice(["improve", "no_worse"]),
            "primary_metric": metric,
            "margin_bp": r.choice([0, 200, 500, 2000]),
            "critical_groups": [{"group": g, "margin_bp": r.choice([0, 500, 3000])} for g in groups],
            "max_units": r.choice([1, 50, 150, 400, 1000]),
            "min_units": r.choice([1, 100]),
            "look_every": r.choice([1, 25, 100]) if units <= 101 else r.choice([50, 100]),
            "seed": r.choice([0, 7, 2**53 - 1]),
            "latency_budget_ms": budget,
            "latency_margin_bp": r.choice([0, 500]),
            "cost_budget_nano_per_answer": 100_000,
            "label_share_bp": r.choice([0, 1000, 5000, 10000]) if judged else r.choice([0, 2000]),
            "hard_checks": listed,
        },
        "run": {
            "run_id": "run",
            "decision_id": f"case-{seed}",
            "stage": r.choice(["offline", "canary"]),
            "decided_at": "2026-12-25T00:00:00Z",
            "state": state,
            "judge_same_family": r.choice([True, False, False, None]) if judged else None,
        },
        "hard_checks": checks,
        "questions": questions,
    }


def differences(a: Any, b: Any, path: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        return [
            d for k in sorted(a.keys() | b.keys()) for d in differences(a.get(k), b.get(k), f"{path}.{k}")
        ]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: {len(a)} entries against {len(b)}"]
        return [
            d for i, (x, y) in enumerate(zip(a, b, strict=True)) for d in differences(x, y, f"{path}[{i}]")
        ]
    numbers = all(isinstance(x, int | float) and not isinstance(x, bool) for x in (a, b))
    # The estimate is a whole number found by search, so rounding may move it by one.
    if numbers and abs(a - b) <= (1 if path.endswith("units_needed") else 1e-9):
        return []
    return [] if a == b else [f"{path}: {a!r} against {b!r}"]


def _sorted_reasons(record: dict[str, Any]) -> dict[str, Any]:
    return record | {
        "reasons": sorted(record["reasons"], key=lambda x: (x["code"], x.get("group") or "")),
        "looks": [
            look | {"intervals": sorted(look["intervals"], key=lambda x: (x["series"], x.get("group") or ""))}
            for look in record["looks"]
        ],
    }


@pytest.mark.parametrize("batch", range(BATCHES))
def test_both_gates_give_the_same_record(batch: int) -> None:
    valid_input, valid_record = _validator("gate_input"), _validator("gate_decision")
    for number in range(batch, CASES, BATCHES):
        case = make_case(SEED * 1_000_000 + number)
        valid_input.validate(case)
        first, second = main_gate(case), second_gate(case)
        found = differences(_sorted_reasons(first), _sorted_reasons(second))
        assert not found, f"case {case['run']['decision_id']}: {found[:8]}"
        valid_record.validate(first)


def test_the_cases_reach_every_decision() -> None:
    reached = {second_gate(make_case(SEED * 1_000_000 + n))["decision"] for n in range(min(CASES, 240))}
    assert reached == {"promote", "roll_back", "hold", "inconclusive"}
