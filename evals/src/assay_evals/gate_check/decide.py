"""The release gate decision, written independently of the main gate from the contracts alone.

Input (plain JSON)::

    {
      "config": <gate_config of records.schema.json>,
      "run": {
        "run_id": str, "decision_id": str, "stage": "offline" | "canary",
        "decided_at": RFC 3339 str,
        "state": "running" | "complete" | "incomplete",
        "judge_same_family": bool          # judge-scored primary only; missing counts as true
      },
      "hard_checks": {<check name>: "pass" | "fail" | "not_run"},   # a missing name is "not_run"
      "questions": [                       # the whole test set, including questions not yet run
        {
          "question_id": str,
          "unit_id": str | null,           # session or cluster_id; null means the question id
          "groups": [str],
          "accepted": bool,                # accepted by a person; missing counts as false
          "live": side | null,             # null: no result yet
          "candidate": side | null
        }
      ]
    }

    side = {
      "score": number | null,      # primary metric in [0, 1], as metrics.json defines it (not flipped).
                                   # From the judge for a judge-scored metric. null: does not apply.
      "latency_ms": int | null,    # null: not measured, so the pair is left out of the latency alarm
      "failed": str | null,        # any string: timeout, error or empty answer; gets the worst score
      "human": number | null       # human score in [0, 1]; read only for units chosen for labelling
    }

``decide`` returns a ``gate_decision`` record. ``evaluate`` returns the record and every interval.

In ``reasons``, ``met`` on the three ``alarm_*`` codes means the alarm fired, and on ``max_sample`` that
the limit was reached. On every other code it means the condition is satisfied. Intervals and margins are
in the metric's own units, so judge-scored values are already multiplied by B.
"""

import hashlib
import json
import math
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import rfc8785

from .interval import BETS, interval
from .order import labelled_units, unit_order

_METRICS = Path(__file__).resolve().parents[4] / "contracts" / "metrics.json"
_GROUP_MINIMUM = 30
_FINAL = ("promote", "roll_back", "inconclusive")
_HUGE = 10**9  # an estimate beyond this many units says nothing useful

type Json = Mapping[str, Any]
# (live, candidate) values of one question, already oriented so that higher is better.
type Pair = tuple[float, float]


@cache
def _metric(name: str) -> tuple[bool, bool]:
    """Return (lower is better, scored by a judge)."""
    listed = json.loads(_METRICS.read_text(encoding="utf-8"))["metrics"]
    if name not in listed:
        raise ValueError(f"'{name}' is not in contracts/metrics.json, so the gate can't use it.")
    entry = listed[name]
    if entry["range"] != [0, 1]:
        raise ValueError(f"'{name}' does not range from 0 to 1, so the gate can't use it.")
    return entry["better"] == "lower", entry["scored_by"] == "judge"


def _nfc(value: Any) -> Any:  # noqa: ANN401 - walks arbitrary JSON
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, Mapping):
        return {_nfc(k): _nfc(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_nfc(v) for v in value]
    return value


def config_sha256(config: Json) -> str:
    return hashlib.sha256(rfc8785.dumps(_nfc(config))).hexdigest()


@dataclass(frozen=True)
class Question:
    groups: frozenset[str]
    accepted: bool
    primary: Pair | None  # the judge's or the code's score
    human: Pair | None
    latency: Pair | None
    needs_label: bool  # has a judge score on both sides but not yet a human one


@dataclass(frozen=True)
class Unit:
    unit_id: str
    questions: tuple[Question, ...]  # only those with a result from both releases


@dataclass(frozen=True)
class Problem:
    """Everything about a run that does not change from look to look."""

    config: Json
    state: str
    hard_checks: tuple[tuple[str, str], ...]
    judged: bool
    calibrated: bool
    scale: float  # B; 1 unless a judge-scored metric is corrected by labels
    labelled: frozenset[str]
    units: tuple[Unit, ...]  # units that entered the gate, in order
    exhausted: bool  # every unit of the test set has been dealt with


def _score(side: Json, key: str, lower_is_better: bool) -> float | None:
    # A failure is the worst outcome. A literal 0 would reward it where lower is better.
    if side.get("failed") is not None:
        return 0.0
    value = side.get(key)
    if value is None:
        return None
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"A score must lie between 0 and 1, got {value!r}.")
    # 1 - value flips the direction and keeps the score in [0, 1].
    return 1.0 - value if lower_is_better else float(value)


def _latency(side: Json, budget_ms: int) -> float | None:
    if side.get("failed") is not None:
        return 0.0
    took = side.get("latency_ms")
    return None if took is None else float(took <= budget_ms)


def _both(live: float | None, candidate: float | None) -> Pair | None:
    return None if live is None or candidate is None else (live, candidate)


def _question(raw: Json, lower_is_better: bool, judged: bool, budget_ms: int) -> Question:
    live, candidate = raw["live"], raw["candidate"]
    primary = _both(*(_score(s, "score", lower_is_better) for s in (live, candidate)))
    human = _both(*(_score(s, "human", lower_is_better) for s in (live, candidate))) if judged else None
    return Question(
        groups=frozenset(raw.get("groups", ())),
        accepted=raw.get("accepted") is True,
        primary=primary,
        human=human,
        latency=_both(_latency(live, budget_ms), _latency(candidate, budget_ms)),
        needs_label=judged and primary is not None and human is None,
    )


def _check_config(config: Json) -> None:
    groups = [g["group"] for g in config["critical_groups"]]
    if len(groups) != len(set(groups)):
        raise ValueError("A critical group is listed twice.")
    if config["mode"] not in ("improve", "no_worse"):
        raise ValueError(f"Unknown mode {config['mode']!r}.")
    if config["look_every"] < 1 or config["max_units"] < 1 or config["seed"] < 0:
        raise ValueError("look_every and max_units must be at least 1, and seed at least 0.")
    if not 0 <= config["label_share_bp"] <= 10000:
        raise ValueError("label_share_bp must lie between 0 and 10000.")


def prepare(data: Json) -> Problem:
    """Read the input and work out which units have entered the gate."""
    config, run = data["config"], data["run"]
    _check_config(config)
    state = run["state"]
    if state not in ("running", "complete", "incomplete"):
        raise ValueError(f"Unknown run state {state!r}.")
    lower_is_better, judged = _metric(config["primary_metric"])
    share = config["label_share_bp"]
    corrected = judged and share > 0

    by_unit: dict[str, list[Json]] = {}
    seen: set[str] = set()
    for raw in data["questions"]:
        question_id = raw["question_id"]
        if question_id in seen:
            raise ValueError(f"Question {question_id!r} appears twice.")
        seen.add(question_id)
        unit_id = raw.get("unit_id")
        by_unit.setdefault(question_id if unit_id is None else unit_id, []).append(raw)
    chosen = labelled_units(config["seed"], by_unit, share) if corrected else set()

    units: list[Unit] = []
    exhausted = True
    for unit_id in unit_order(config["seed"], by_unit):
        if len(units) == config["max_units"]:
            exhausted = False
            break
        raws = by_unit[unit_id]
        paired = [r for r in raws if r.get("live") is not None and r.get("candidate") is not None]
        questions = tuple(_question(r, lower_is_better, judged, config["latency_budget_ms"]) for r in paired)
        waits_for_result = state != "complete" and len(paired) < len(raws)
        waits_for_label = unit_id in chosen and any(q.needs_label for q in questions)
        # Everything behind a waiting unit waits too, or arrival order would leak into the sample.
        if waits_for_result or waits_for_label:
            exhausted = False
            break
        if questions:
            units.append(Unit(unit_id, questions))

    given = data.get("hard_checks", {})
    names = [*config["hard_checks"], *sorted(set(given) - set(config["hard_checks"]))]
    checks = tuple((name, given.get(name, "not_run")) for name in dict.fromkeys(names))
    if any(result not in ("pass", "fail", "not_run") for _, result in checks):
        raise ValueError("A hard check is 'pass', 'fail' or 'not_run'.")
    return Problem(
        config=config,
        state=state,
        hard_checks=checks,
        judged=judged,
        calibrated=not judged or (corrected and run.get("judge_same_family", True) is False),
        scale=20000 / share - 1 if corrected else 1.0,
        labelled=frozenset(chosen),
        units=tuple(units),
        exhausted=exhausted,
    )


def look_points(problem: Problem) -> list[int]:
    """Unit counts at which the gate looks."""
    n, config = len(problem.units), problem.config
    points = list(range(config["look_every"], n + 1, config["look_every"]))
    ended = problem.state != "running" or problem.exhausted or n == config["max_units"]
    if ended and (not points or points[-1] != n):
        points.append(n)
    return points


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def _difference(pairs: Sequence[Pair]) -> float:
    return _mean([c for _, c in pairs]) - _mean([live for live, _ in pairs])


def _metric_difference(problem: Problem, unit: Unit, group: str | None) -> float | None:
    """The unit's value for the primary metric, already divided by B."""
    used = [q for q in unit.questions if q.primary is not None and (group is None or group in q.groups)]
    if not used:
        return None
    value = _difference([q.primary for q in used if q.primary is not None])
    if unit.unit_id in problem.labelled:
        human = _difference([q.human for q in used if q.human is not None])
        value += (human - value) / (problem.config["label_share_bp"] / 10000)
    # Rounding can push the extreme value a hair past 1.
    return max(-1.0, min(1.0, value / problem.scale))


def _latency_difference(unit: Unit) -> float | None:
    pairs = [q.latency for q in unit.questions if q.latency is not None]
    return _difference(pairs) if pairs else None


@dataclass
class Series:
    """Running best bounds over the looks so far, in gate units (before multiplying by B)."""

    lower: float = -1.0
    upper: float = 1.0
    alarm_upper: float = 1.0

    def look(self, differences: Sequence[float], alarm_at: float) -> None:
        lower, upper = interval(differences)
        self.lower = max(self.lower, lower)
        self.upper = min(self.upper, upper)
        self.alarm_upper = min(self.alarm_upper, interval(differences, alarm_at)[1])

    @property
    def crossed(self) -> bool:
        return self.lower > self.upper


def units_needed(differences: Sequence[float], line: float) -> int | None:
    """Estimate how many more units until the interval clears ``line``.

    Assumes future units repeat the current spread, so each bet keeps its average log growth, and finds
    the first total at which the capital at ``line`` would reach 40.
    """
    n = len(differences)
    if n == 0 or line <= -1.0 or _mean(differences) <= line:
        return None
    growth = [_mean([math.log1p(f * (d - line) / (1.0 + line)) for d in differences]) for f in BETS]
    best = max(growth)
    if best <= 0.0:
        return None

    def reaches(total: int) -> bool:
        mean = math.fsum(math.exp(total * (g - best)) for g in growth) / len(growth)
        return total * best + math.log(mean) >= math.log(40)

    low, high = 0, 1
    while not reaches(high):
        low, high = high, high * 2
        if high > _HUGE:
            return None
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if reaches(middle) else (middle, high)
    return max(1, high - n)


def _reason(
    code: str, met: bool, value: float | str | None, line: float | None, group: str | None = None
) -> dict[str, Any]:
    reason: dict[str, Any] = {"code": code, "met": met, "value": value, "line": line}
    if group is not None:
        reason["group"] = group
    return reason


def _alarm(
    code: str, series: Series, line: float, scale: float, gates: bool, group: str | None = None
) -> dict[str, Any]:
    fired = gates and series.alarm_upper < line / scale
    return _reason(code, fired, series.alarm_upper * scale, line, group)


class Gate:
    """The intervals carried from look to look."""

    def __init__(self, problem: Problem) -> None:
        self.problem = problem
        config = problem.config
        self.groups: list[tuple[str, float]] = [
            (g["group"], -g["margin_bp"] / 10000) for g in config["critical_groups"]
        ]
        self.line = 0.0 if config["mode"] == "improve" else -config["margin_bp"] / 10000
        self.latency_line = -config["latency_margin_bp"] / 10000
        # K alarms: the primary metric, latency and each critical group.
        self.alarm_at = 20.0 * (2 + len(self.groups))
        self.primary = Series()
        self.by_group = {name: Series() for name, _ in self.groups}
        self.latency = Series()

    def _values(self, units: Sequence[Unit], group: str | None) -> list[float]:
        found = (_metric_difference(self.problem, u, group) for u in units)
        return [v for v in found if v is not None]

    def look(self, n: int) -> tuple[str, list[dict[str, Any]], int | None]:
        """Update the intervals with the first ``n`` units and apply the decision table."""
        problem, config = self.problem, self.problem.config
        units = problem.units[:n]
        scale = problem.scale
        primary = self._values(units, None)
        self.primary.look(primary, self.alarm_at)
        for name, _ in self.groups:
            self.by_group[name].look(self._values(units, name), self.alarm_at)
        latency = [v for v in (_latency_difference(u) for u in units) if v is not None]
        self.latency.look(latency, self.alarm_at)

        unaccepted = sum(not q.accepted for u in units for q in u.questions)
        consistent = not any(s.crossed for s in (self.primary, self.latency, *self.by_group.values()))
        at_limit = n >= config["max_units"] or (problem.exhausted and n == len(problem.units))
        complete = problem.state != "incomplete"

        conditions = [
            _reason(
                "primary_above_line",
                self.primary.lower > self.line / scale,
                self.primary.lower * scale,
                self.line,
            )
        ]
        for name, line in self.groups:
            series = self.by_group[name]
            size = sum(q.primary is not None and name in q.groups for u in units for q in u.questions)
            above = series.lower > line / scale
            conditions.append(_reason("group_above_line", above, series.lower * scale, line, name))
            conditions.append(_reason("group_size", size >= _GROUP_MINIMUM, size, _GROUP_MINIMUM, name))
        conditions.append(_reason("min_units", n >= config["min_units"], n, config["min_units"]))
        conditions += [
            _reason("hard_check", result == "pass", result, None, name)
            for name, result in problem.hard_checks
        ]
        kind = "judge" if problem.judged else "code"
        conditions.append(_reason("metric_calibrated", problem.calibrated, kind, None))
        conditions.append(_reason("questions_accepted", unaccepted == 0, unaccepted, 0))
        promotable = all(c["met"] for c in conditions)

        # SPEC 4.5: a judge that may not gate may not roll a release back either.
        gates = problem.calibrated
        alarms = [_alarm("alarm_primary", self.primary, self.line, scale, gates)]
        alarms += [
            _alarm("alarm_group", self.by_group[name], line, scale, gates, name) for name, line in self.groups
        ]
        alarms.append(_alarm("alarm_latency", self.latency, self.latency_line, 1.0, True))

        if complete and any(result == "fail" for _, result in problem.hard_checks):
            decision = "roll_back"
        elif unaccepted or not consistent:
            decision = "hold"
        elif complete and any(a["met"] for a in alarms):
            decision = "roll_back"
        elif complete and promotable:
            decision = "promote"
        elif at_limit:
            decision = "inconclusive"
        else:
            decision = "hold"

        reasons = [
            *conditions,
            *alarms,
            _reason("max_sample", at_limit, n, config["max_units"]),
            _reason("run_complete", complete, None, None),
            _reason("interval_consistent", consistent, None, None),
        ]
        needed = None
        if decision in ("hold", "inconclusive") and not conditions[0]["met"]:
            needed = units_needed(primary, self.line / scale)
        return decision, reasons, needed


@dataclass(frozen=True)
class Look:
    """What the gate saw at one look, in the metric's own units."""

    units: int
    decision: str
    primary: tuple[float, float, float]  # lower, upper, alarm_upper
    groups: dict[str, tuple[float, float, float]]
    latency: tuple[float, float, float]


def _shown(series: Series, scale: float) -> tuple[float, float, float]:
    return series.lower * scale, series.upper * scale, series.alarm_upper * scale


def run_looks(problem: Problem, run: Json, points: Sequence[int]) -> tuple[dict[str, Any], list[Look]]:
    """Look at each point in turn, stopping at the first final decision."""
    gate = Gate(problem)
    looks: list[Look] = []
    decision, needed, units = "hold", None, 0
    reasons: list[dict[str, Any]] = []
    for units in points:
        decision, reasons, needed = gate.look(units)
        looks.append(
            Look(
                units=units,
                decision=decision,
                primary=_shown(gate.primary, problem.scale),
                groups={name: _shown(s, problem.scale) for name, s in gate.by_group.items()},
                latency=_shown(gate.latency, 1.0),
            )
        )
        if decision in _FINAL:
            break
    if not looks:
        # No look is due yet. Report the state of an empty gate, and never act on it.
        _, reasons, needed = gate.look(0)
    record: dict[str, Any] = {
        "decision_id": run["decision_id"],
        "run_id": run["run_id"],
        "config_sha256": config_sha256(problem.config),
        "stage": run["stage"],
        "decision": decision,
        "look": len(looks),
        "units": units,
        "decided_at": run["decided_at"],
        "reasons": reasons,
    }
    if needed is not None:
        record["units_needed"] = needed
    return record, looks


def evaluate(data: Json) -> tuple[dict[str, Any], list[Look]]:
    problem = prepare(data)
    return run_looks(problem, data["run"], look_points(problem))


def decide(data: Json) -> dict[str, Any]:
    """Return the gate decision record for the input described in the module docstring."""
    return evaluate(data)[0]
