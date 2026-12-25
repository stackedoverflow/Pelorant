"""Recompute a stored decision from the raw results and list every disagreement.

This lets anyone verify a past decision without trusting the code that made it.
"""

import math
from collections.abc import Mapping
from typing import Any

from .decide import Json, prepare, run_looks
from .schema import schema_errors

# The agreement the two implementations owe each other.
_TOLERANCE = 1e-9


def _same(stored: object, recomputed: object) -> bool:
    if isinstance(stored, bool) or isinstance(recomputed, bool):
        return stored is recomputed
    if isinstance(stored, int | float) and isinstance(recomputed, int | float):
        return math.isclose(stored, recomputed, rel_tol=0.0, abs_tol=_TOLERANCE)
    return stored == recomputed


def _label(item: Mapping[str, Any]) -> str:
    name = str(item["code"] if "code" in item else item["series"])
    return f"{name}[{item['group']}]" if "group" in item else name


def _keyed(items: list[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    keyed: dict[str, Mapping[str, Any]] = {}
    for item in items:
        key = _label(item)
        while key in keyed:  # a repeated entry must show up, not overwrite the first
            key += " (repeated)"
        # A reason may leave out a null value or line; that says the same as writing it.
        keyed[key] = {"value": None, "line": None, **item} if "code" in item else item
    return keyed


def _compare(where: str, stored: Mapping[str, Any], expected: Mapping[str, Any]) -> list[str]:
    """Compare two objects field by field. Lists of reasons and intervals are matched by name."""
    found: list[str] = []
    for name in sorted(stored.keys() | expected.keys()):
        here = f"{where}{name}"
        if name not in stored:
            found.append(f"{here}: missing from the record.")
        elif name not in expected:
            found.append(f"{here}: in the record but not produced by recomputing.")
        elif name in ("reasons", "intervals"):
            found += _compare(f"{here} ", _keyed(stored[name]), _keyed(expected[name]))
        elif name == "looks":
            numbered = [{f"look {i}": look for i, look in enumerate(r[name], 1)} for r in (stored, expected)]
            found += _compare(where, *numbered)
        elif isinstance(expected[name], dict):
            found += _compare(f"{here} ", stored[name], expected[name])
        elif not _same(stored[name], expected[name]):
            found.append(f"{here}: the record says {stored[name]!r}, recomputing gives {expected[name]!r}.")
    return found


def recheck(record: Json, results: Json) -> list[str]:
    """Return one sentence per disagreement; an empty list means the record holds up.

    ``results`` is a ``gate_input``. Results that arrived after the decision are ignored: the gate is
    replayed only up to the number of units the record says it used. ``decision_id`` and ``decided_at``
    can't be recomputed and are not compared.
    """
    if problems := schema_errors(record, "gate_decision"):
        return [f"schema: {problem}." for problem in problems]
    problem = prepare(results)
    every, maximum = problem.config["look_every"], problem.config["max_units"]
    stored_units = record["units"]
    available = len(problem.units)
    found: list[str] = []
    if not 0 <= stored_units <= available:
        found.append(f"units: the record used {stored_units}, but only {available} can enter the gate.")
    elif stored_units % every and stored_units not in (maximum, available):
        found.append(f"units: {stored_units} is not a point where this configuration looks.")

    upto = max(0, min(stored_units, available))
    points = list(range(every, upto + 1, every))
    # A look between two multiples happens only when a run ends. A record with look 0 made none.
    if record["look"] > 0 and (not points or points[-1] != upto):
        points.append(upto)
    expected = run_looks(problem, results["run"], points)
    echoed = {"decision_id": record["decision_id"], "decided_at": record["decided_at"]}
    return found + _compare("", record, expected | echoed)
