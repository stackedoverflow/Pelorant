"""The measured parts of a `report` (records.schema.json), from the saved results alone."""

import math
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pelorant_evals.gate.inputs import GateInput
from pelorant_evals.gate.interval import Bounds, Sample
from pelorant_evals.gate.metrics import metric
from pelorant_evals.gate.units import enter
from pelorant_evals.metrics import METRICS, Score, Scorecard, aggregate, parse_trace, score_answer
from pelorant_evals.run.runner import PRIMARY, TIME, Item, Plan, Reply, Result, Role, gate_input

_LABELS = {
    "all": "All questions",
    "unanswerable": "Unanswerable",
    "access_restricted": "No access",
    "lookup": "Lookup",
    "multi_step": "Multi-step",
    "numeric": "Numbers",
    "time_sensitive": "Time-sensitive",
    "comparison": "Comparison",
    "conflicting_source": "Conflicting sources",
}
_FEW = 30


def _mean(values: Sequence[float]) -> float | None:
    return math.fsum(values) / len(values) if values else None


def _p95(values: Sequence[float]) -> float | None:
    """Nearest rank, so the figure is one that was really seen."""
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1] if ordered else None


def _compared(plan: Plan, results: Sequence[Result], decision: Mapping[str, Any] | None) -> set[str]:
    """The questions the report speaks about: the ones the gate's last look had in."""
    have = {(r.question_id, r.role) for r in results}
    paired = {i.question_id for i in plan.items if all((i.question_id, r) in have for r in plan.roles)}
    if decision is None:
        return paired
    ended = any(r["code"] == "run_complete" and r["met"] for r in decision["reasons"])
    state: Literal["complete", "running"] = "complete" if ended else "running"
    given = GateInput.model_validate(gate_input(plan, results, state))
    units = {
        u.unit_id for u in enter(given, metric(plan.config["primary_metric"])).units[: decision["units"]]
    }
    return {i.question_id for i in plan.items if i.unit_id in units and i.question_id in paired}


def _rows(
    plan: Plan,
    found: Mapping[tuple[str, Role], Result],
    used: Sequence[Item],
    decision: Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    gated: dict[str | None, Mapping[str, Any]] = {}
    if decision is not None and decision["looks"]:
        for i in decision["looks"][-1]["intervals"]:
            if i["series"] != "latency":
                gated[i.get("group", "all")] = i
    margins = {g["group"]: g["margin_bp"] for g in plan.config["critical_groups"]}
    rows = []
    for group in ["all", *sorted({g for i in used for g in i.groups})]:
        mine = [i for i in used if group == "all" or group in i.groups]
        sides: dict[str, list[float]] = {"live": [], "candidate": []}
        units: dict[str, list[float]] = {}
        for item in mine:
            scores = {r: found[item.question_id, r].scores[PRIMARY] or 0.0 for r in plan.roles}
            for role, score in scores.items():
                sides[role].append(score)
            units.setdefault(item.unit_id, []).append(scores.get("candidate", 0.0) - scores["live"])
        compared = "candidate" in plan.roles
        deltas = [math.fsum(v) / len(v) for v in units.values()] if compared else []
        change = _mean(deltas)
        few = len(mine) < _FEW
        lower = upper = alarm = None
        if compared and deltas:
            known = gated.get(group)
            if known is None:
                bounds = Bounds().after(Sample.of([max(-1.0, min(1.0, d)) for d in deltas]))
                lower, upper = bounds.lower, bounds.upper
            else:
                lower, upper, alarm = known["lower"], known["upper"], known["alarm_upper"]
        state = "unclear"
        if few:
            state, lower, upper = "too_few", None, None
        elif lower is not None and upper is not None:
            if lower > 0:
                state = "better"
            elif upper < 0:
                state = "worse"
            elif group in margins and lower > -margins[group] / 10_000:
                state = "no_worse"
        rows.append(
            {
                "group": group,
                "label": _LABELS.get(group, group.replace("_", " ").capitalize()),
                "critical": group in margins,
                "questions": len(mine),
                "units": len(units),
                "live": _mean(sides["live"]),
                "candidate": _mean(sides["candidate"]),
                "change": change,
                "lower": lower,
                "upper": upper,
                "alarm_upper": alarm,
                "margin_bp": margins.get(group),
                "state": state,
            }
        )
    return rows


def build(
    plan: Plan,
    results: Sequence[Result],
    replies: Mapping[str, Reply],
    decision: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """`replies` is by trace ID. The caller adds what only it knows: the run, names, releases."""
    found = {(r.question_id, r.role): r for r in results}
    compared = _compared(plan, results, decision)
    used = sorted((i for i in plan.items if i.question_id in compared), key=lambda i: i.question_id)
    budget: int = plan.config["latency_budget_ms"]
    stage_metrics: dict[str, list[Any]] = {"live": [], "candidate": []}
    seen: dict[str, dict[str, list[float]]] = {}
    for role in plan.roles:
        cards: list[tuple[Item, Scorecard]] = []
        times, costs, tokens = [], [], []
        for item in used:
            result = found[item.question_id, role]
            reply = replies[result.trace_id]
            trace = parse_trace(reply.trace)
            times.append(trace.total_us / 1000)
            costs.append(float(trace.cost_nano))
            tokens.append(float(sum(c["input_tokens"] for c in reply.trace["calls"])))
            gold = item.gold[role]
            if gold is not None:
                cards.append((item, score_answer(trace, gold, item.key, reply.answer, item.text, budget)))
        seen[role] = {"time": times, "cost": costs, "tokens": tokens}
        for name in METRICS:
            scores = [
                Score(i.question_id, i.unit_id, c.result(name), i.groups)
                for i, c in cards
                if any(r.metric == name for r in c.results)
            ]
            if scores:
                stage_metrics[role].append(aggregate(scores, name, "all", plan.config["seed"]).stage_metric())

    compared_two = "candidate" in plan.roles
    changes = {"fixed": 0, "introduced": 0, "still_failing": 0, "still_right": 0}
    if compared_two:
        for item in used:
            before, after = (found[item.question_id, r].scores[PRIMARY] == 1 for r in ("live", "candidate"))
            if before:
                changes["still_right" if after else "introduced"] += 1
            else:
                changes["fixed" if after else "still_failing"] += 1

    def of(role: str, what: str, how: Any) -> float | None:  # noqa: ANN401 - a summarising function
        return how(seen[role][what]) if role in seen else None

    speed_cost = [
        {"measure": measure, "unit": unit, "live": of("live", what, how), "candidate": of("candidate", what, how),
         "budget": limit}
        for measure, unit, what, how, limit in (
            ("Time to the full answer, 95th percentile", "ms", "time", _p95, budget),
            ("Cost per answer", "nano_usd", "cost", _mean, plan.config["cost_budget_nano_per_answer"] or None),
            ("Tokens sent per answer", "tokens", "tokens", _mean, None),
        )
    ]  # fmt: skip
    return {
        "rows": _rows(plan, found, used, decision),
        "stage_metrics": stage_metrics,
        "questions_changed": changes,
        "speed_cost": speed_cost,
        "on_time": _on_time(plan, found, used, decision),
    }


def _on_time(
    plan: Plan,
    found: Mapping[tuple[str, Role], Result],
    used: Sequence[Item],
    decision: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The shares are measured; the change and its bounds are the gate's, so without a look there are none."""
    looks = [] if decision is None else decision["looks"]
    latency = next((i for i in looks[-1]["intervals"] if i["series"] == "latency"), None) if looks else None
    budget = plan.config["latency_budget_ms"]

    def share(role: Role) -> float | None:
        if role not in plan.roles:
            return None
        results = [found[i.question_id, role] for i in used]
        return _mean([float(r.failed is None and (r.scores[TIME] or 0) <= budget) for r in results])

    return {
        "budget_ms": budget,
        "margin_bp": plan.config["latency_margin_bp"],
        "units": len({i.unit_id for i in used}) if latency is None else latency["units"],
        "live": share("live"),
        "candidate": share("candidate"),
        "change": None if latency is None else latency["mean"],
        **{k: None if latency is None else latency[k] for k in ("lower", "upper", "alarm_upper")},
    }
