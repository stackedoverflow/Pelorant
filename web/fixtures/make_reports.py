"""Make the release report's fixture data, one file per state (SPEC 5.6).

Nothing here is a measured result. Outcomes are drawn at random from chances chosen to reach each state,
then judged by the real gate, so every interval, reason and decision is consistent. Each file says
`"data": "fixture"` and the page must show it.

Run from the repo root: uv run python web/fixtures/make_reports.py
"""

import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from pelorant_evals.gate_check import decide, interval, unit_order
from jsonschema.validators import validator_for

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).parent / "report"
SCHEMA = json.loads((ROOT / "contracts/records.schema.json").read_text())
DEV = [
    json.loads(line)
    for line in (ROOT / "fixtures/halden-rail/hr-policy/questions.dev.jsonl").read_text().splitlines()
]
LABELS = {
    "unanswerable": "Unanswerable",
    "access_restricted": "No access",
    "lookup": "Lookup",
    "multi_step": "Multi-step",
    "numeric": "Numbers",
    "time_sensitive": "Time-sensitive",
    "comparison": "Comparison",
    "conflicting_source": "Conflicting sources",
}
CRITICAL = ("unanswerable", "access_restricted")
SEED = 20261225
BUDGET_MS = 3000

# (chance live is right, chance the candidate fixes a wrong answer, chance it breaks a right one)
Chances = tuple[float, float, float]
SAME: Chances = (0.82, 0.2, 0.044)
STEADY: Chances = (0.95, 0.5, 0.01)
STATES: dict[str, dict[str, Any]] = {
    "ready": {"default": (0.76, 0.5, 0.03), "critical": STEADY},
    "rejected": {"default": (0.66, 0.6, 0.02), "critical": STEADY, "unanswerable": (0.95, 0.1, 0.17)},
    "rolled_back": {"default": (0.78, 0.35, 0.04), "critical": STEADY, "stage": "canary", "slow": 0.24},
    "inconclusive": {"default": SAME, "critical": STEADY},
    "running": {"default": (0.76, 0.35, 0.05), "critical": STEADY, "done": 260},
    "not_calibrated": {"default": (0.76, 0.5, 0.03), "critical": STEADY, "metric": "answer.supported"},
    "stopped": {"default": (0.76, 0.4, 0.04), "critical": STEADY, "done": 410, "incomplete": True},
}


def expected(key: dict[str, Any]) -> str:
    match key["type"]:
        case "number":
            return f"{key['value']} {key.get('unit') or ''}".strip()
        case "refusal":
            return "Decline to answer"
        case "list":
            return ", ".join(item[0] for item in key["items"])
        case "choice":
            return key["options"][key["value"]][0]
        case "text":
            return "; ".join(key["facts"])
        case _:
            return key["value"]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make(state: str, plan: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    r = random.Random(f"{SEED}:{state}")
    total, canary = 1180, plan.get("stage") == "canary"
    kinds = [q["type"] for q in DEV]
    questions, own_text = [], {}
    for i in range(total):
        source = DEV[i] if i < len(DEV) else None
        kind = source["type"] if source else r.choice(kinds)
        # A narrow group stays under 30 questions, so the report shows "too few".
        if kind == "conflicting_source" and i >= len(DEV):
            kind = "lookup"
        p, fix, breaks = plan.get(kind) or plan["critical" if kind in CRITICAL else "default"]
        live = r.random() < p
        candidate = (r.random() >= breaks) if live else (r.random() < fix)

        def side(right: bool, slow: float) -> dict[str, Any]:
            took = int(r.lognormvariate(7.1, 0.25)) + (BUDGET_MS if r.random() < slow else 0)
            return {"score": float(right), "latency_ms": took, "failed": None, "human": None}

        question_id = f"fixture-{i + 1:04}"
        questions.append(
            {
                "question_id": question_id,
                "unit_id": source["cluster_id"] if source else f"unit-{i + 1:04}",
                "groups": [kind],
                "accepted": True,
                "live": side(live, 0.02),
                "candidate": side(candidate, plan.get("slow", 0.02)),
            }
        )
        if source:
            own_text[question_id] = source

    if done := plan.get("done"):
        order = {u: n for n, u in enumerate(unit_order(SEED, [str(q["unit_id"]) for q in questions]))}
        for q in questions:
            if order[str(q["unit_id"])] >= done:
                q["live"] = q["candidate"] = None
    metric = plan.get("metric", "answer.correct")
    run_state = "incomplete" if plan.get("incomplete") else "running" if done else "complete"
    config = {
        "schema_version": 1, "mode": "improve", "primary_metric": metric, "margin_bp": 500,
        "critical_groups": [{"group": g, "margin_bp": 500} for g in CRITICAL],
        "max_units": 1180, "min_units": 100, "look_every": 100, "seed": SEED,
        "latency_budget_ms": BUDGET_MS, "latency_margin_bp": 500, "cost_budget_nano_per_answer": 200_000,
        "label_share_bp": 0, "hard_checks": ["isolation", "deleted_content", "invented_sources"],
    }  # fmt: skip
    checks = dict.fromkeys(config["hard_checks"], "pass")
    if run_state != "complete":
        checks["isolation"] = "not_run"
    ranks = {u: n for n, u in enumerate(unit_order(SEED, [str(q["unit_id"]) for q in questions]))}
    # A canary takes units as listed, so list them in the order the rest of this script assumes.
    listed = sorted(questions, key=lambda q: ranks[str(q["unit_id"])])
    decision = decide(
        {
            "config": config,
            "run": {
                "run_id": f"fixture-{state}", "decision_id": f"fixture-{state}-decision",
                "stage": "canary" if canary else "offline", "decided_at": "2026-12-25T09:30:00Z",
                "state": run_state, "judge_same_family": None,
            },
            "hard_checks": checks,
            "questions": listed,
        }
    )  # fmt: skip

    used = [q for q in questions if q["live"] and ranks[str(q["unit_id"])] < decision["units"]]
    last = {(i["series"], i.get("group")): i for i in decision["looks"][-1]["intervals"]}
    judged = metric == "answer.supported"  # by a judge nobody has calibrated
    rows = []
    for group in ("all", *LABELS):
        mine = [q for q in used if group == "all" or group in q["groups"]]
        diffs = defaultdict(list)
        for q in mine:
            diffs[q["unit_id"]].append(q["candidate"]["score"] - q["live"]["score"])
        values = [sum(v) / len(v) for v in diffs.values()]
        known = last.get(("primary", None) if group == "all" else ("group", group))
        lower, upper = (known["lower"], known["upper"]) if known else interval(values)
        few, critical = len(mine) < 30, group in CRITICAL
        rows.append(
            {
                "group": group,
                "label": "All questions" if group == "all" else LABELS[group],
                "critical": critical,
                "questions": len(mine),
                "units": len(values),
                "live": sum(q["live"]["score"] for q in mine) / len(mine) if mine else None,
                "candidate": sum(q["candidate"]["score"] for q in mine) / len(mine) if mine else None,
                "change": sum(values) / len(values) if values else None,
                "lower": None if few else lower,
                "upper": None if few else upper,
                "alarm_upper": known["alarm_upper"] if known else None,
                "margin_bp": 500 if critical else None,
                "state": "too_few" if few else "not_judged" if judged else "better" if lower > 0 else "worse" if upper < 0
                else "no_worse" if critical and lower > -0.05 else "unclear",
            }
        )  # fmt: skip

    items = []
    now_used = {q["question_id"] for q in used}

    def change(q: dict[str, Any]) -> str:
        if q["question_id"] not in now_used:
            return "not_compared"
        live, candidate = q["live"]["score"], q["candidate"]["score"]
        return (
            ("still_right" if candidate else "introduced")
            if live
            else ("fixed" if candidate else "still_failing")
        )

    # Only 240 question texts exist. The questions a reader opens first get them first, never one text twice.
    rank = ("introduced", "still_failing", "fixed", "still_right", "not_compared")
    texts = defaultdict(list)
    for source in reversed(DEV):
        texts[source["type"]].append(source)
    for q in sorted(questions, key=lambda q: (rank.index(change(q)), q["question_id"])):
        spare = texts[q["groups"][0]]
        if not spare:
            continue
        mine = own_text.get(q["question_id"])
        source = spare.pop(spare.index(mine) if mine in spare else -1)
        question_id, kind = q["question_id"], change(q)
        compared = kind != "not_compared"
        live, candidate = (bool(q[r]["score"]) if compared else False for r in ("live", "candidate"))
        refusal = source["key"]["type"] == "refusal"
        answer = expected(source["key"])

        def shown(
            right: bool,
            compared: bool = compared,
            answer: str = answer,
            refusal: bool = refusal,
            n: str = question_id,
            role: str = "",
        ) -> dict[str, Any]:
            if not compared:
                return {"verdict": "not_run", "read": "", "trace_id": None, "score": None}
            read = answer if right else "Answered anyway" if refusal else "Declined to answer"
            return {
                "verdict": "right" if right else "wrong",
                "read": read,
                "trace_id": f"{n}-{role}",
                "score": float(right),
            }

        items.append(
            {
                "question_id": question_id, "question": source["text"], "groups": [source["type"]],
                "expected": answer, "should_refuse": refusal, "live": shown(live, role="live"),
                "candidate": shown(candidate, role="candidate"),
                "change": kind,
                "lost_at": None if kind not in ("introduced", "still_failing") else "refusal" if refusal
                else r.choice(["retrieval", "reranking", "packing", "generation"]),
                "not_compared_because": None if compared else "not_reached",
            }
        )  # fmt: skip
    items.sort(key=lambda i: (rank.index(i["change"]), i["question_id"]))
    changes = Counter((q["live"]["score"], q["candidate"]["score"]) for q in used)

    speed = last["latency", None]

    def on_time(role: str) -> float:
        return sum(q[role]["latency_ms"] <= BUDGET_MS for q in used) / len(used)

    def p95(role: str) -> float:
        times = sorted(q[role]["latency_ms"] for q in used)
        return float(times[int(0.95 * (len(times) - 1))])

    # Live, then candidate. More passages kept means more evidence reaches the prompt.
    stages = [("retrieval", "retrieval.recall_at_k", 10, 0.96, 0.96), ("reranking", "rerank.promoted", None, 0.04, 0.04),
              ("context", "context.evidence_recall", None, 0.86, 0.93),
              ("answer", metric, None, rows[0]["live"], rows[0]["candidate"]),
              ("citations", "citation.recall", None, 0.95, 0.97), ("trace", "trace.complete", None, 1.0, 1.0)]  # fmt: skip
    report = {
        "names": {"organisation": "Halden Rail", "domain": "HR policy", "live": "12", "candidate": "13"},
        "updated_at": "2026-12-25T09:30:00Z",
        "run": {
            "run_id": f"fixture-{state}", "org_id": "fixture-org", "domain_id": "fixture-domain",
            "kind": "comparison", "state": run_state, "live_release": sha("12"), "candidate_release": sha("13"),
            "test_set": "Live questions" if canary else "HR policy release test", "test_set_version": "1",
            "generated_share_bp": 0 if canary else 10000, "accepted_share_bp": 10000,
            "judge_version": "fixture-judge" if metric == "answer.supported" else None,
            "metric_version": "1", "code_version": "fixture", "seed": SEED, "hardware": "Fixture, no hardware used",
            "started_at": "2026-12-25T08:10:00Z",
            "finished_at": None if run_state == "running" else "2026-12-25T09:30:00Z",
            "cost_nano": 170_000 * len(used), "sealed_looks": 0 if canary else 3, "data": "fixture",
            "traffic": "simulated", "trace_complete_bp": 10000,
            **({"incomplete_reason": "The spending limit for this run was reached."} if plan.get("incomplete") else {}),
        },
        "config": config,
        "decision": decision,
        "rows": rows,
        "on_time": {
            "budget_ms": BUDGET_MS, "margin_bp": 500, "units": speed["units"], "live": on_time("live"),
            "candidate": on_time("candidate"), "change": speed["mean"],
            **{k: speed[k] for k in ("lower", "upper", "alarm_upper")},
        },
        "stage_metrics": {
            role: [
                {"stage": s, "metric": m, "k": k, "group": "all", "units": len(used), "value": v[n],
                 "lower": max(0.0, v[n] - 0.015), "upper": min(1.0, v[n] + 0.012), "method": "bootstrap"}
                for s, m, k, *v in stages
            ]
            for n, role in enumerate(("live", "candidate"))
        },
        "manifest_changes": [
            {"path": "reranker.keep", "before": "6", "after": "10"},
            {"path": "token_budget", "before": "2400", "after": "3200"},
            {"path": "prompt.sha256", "before": sha("prompt-a"), "after": sha("prompt-b")},
        ],
        "hard_checks": [
            {"check": c, "state": s, **({"attempts": 1200, "run_id": f"fixture-{c}"} if s == "pass" else {})}
            for c, s in checks.items()
        ],
        "questions_changed": {
            "fixed": changes[0.0, 1.0], "introduced": changes[1.0, 0.0], "still_failing": changes[0.0, 0.0],
            "still_right": changes[1.0, 1.0],
        },
        "speed_cost": [
            {"measure": "Time to the full answer, 95th percentile", "unit": "ms", "live": p95("live"),
             "candidate": p95("candidate"), "budget": BUDGET_MS},
            {"measure": "Cost per answer", "unit": "nano_usd", "live": 78_000, "candidate": 92_000, "budget": 200_000},
            {"measure": "Tokens sent per answer", "unit": "tokens", "live": 1980, "candidate": 2610, "budget": None},
        ],
        "judge": {"name": "fixture-judge", "calibrated": False, "labels": 0, "sensitivity": None, "specificity": None}
        if metric == "answer.supported" else None,
    }  # fmt: skip
    return report, {"group": "all", "total": len(used), "items": items}


def check(name: str, value: dict[str, Any]) -> None:
    schema = {"$ref": f"#/$defs/{name}", "$defs": SCHEMA["$defs"]}
    validator_for(SCHEMA)(schema).validate(value)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for state, plan in STATES.items():
        report, questions = make(state, plan)
        check("report", report)
        check("report_questions", questions)
        for suffix, value in (("", report), ("-questions", questions)):
            (OUT / f"{state}{suffix}.json").write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n")
        d, top = report["decision"], report["rows"][0]
        fired = [
            f"{x['code']} {x.get('group', '')}".strip()
            for x in d["reasons"]
            if "alarm" in x["code"] and x["met"]
        ]
        print(f"{state:15} {d['decision']:12} look {d['look']:2} units {d['units']:4} "
              f"[{top['lower']:+.3f}, {top['upper']:+.3f}] alarms {fired} needed {d.get('units_needed')}")  # fmt: skip
