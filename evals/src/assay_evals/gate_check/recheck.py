"""Recompute a stored decision from the raw results and list every disagreement.

This lets anyone verify a past decision without trusting the code that made it.
"""

import math
from collections.abc import Mapping
from typing import Any

from .decide import Json, prepare, run_looks

# The agreement the two implementations owe each other.
_TOLERANCE = 1e-9
_FIELDS = ("run_id", "config_sha256", "stage", "decision", "look", "units", "units_needed")


def _same(stored: object, recomputed: object) -> bool:
    if isinstance(stored, bool) or isinstance(recomputed, bool):
        return stored is recomputed
    if isinstance(stored, int | float) and isinstance(recomputed, int | float):
        return math.isclose(stored, recomputed, rel_tol=0.0, abs_tol=_TOLERANCE)
    return stored == recomputed


def _by_key(reasons: list[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    keyed: dict[str, Mapping[str, Any]] = {}
    for reason in reasons:
        key = f"{reason['code']}[{reason['group']}]" if "group" in reason else str(reason["code"])
        while key in keyed:  # a repeated condition must show up, not overwrite the first
            key += " (repeated)"
        keyed[key] = reason
    return keyed


def recheck(record: Json, results: Json) -> list[str]:
    """Return one sentence per disagreement; an empty list means the record holds up.

    ``results`` is the input of ``decide``. Results that arrived after the decision are ignored: the gate
    is replayed only up to the number of units the record says it used. ``decision_id`` and
    ``decided_at`` can't be recomputed and are not checked.
    """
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
    expected, _ = run_looks(problem, results["run"], points)

    for field in _FIELDS:
        stored, recomputed = record.get(field), expected.get(field)
        if not _same(stored, recomputed):
            found.append(f"{field}: the record says {stored!r}, recomputing gives {recomputed!r}.")

    mine, theirs = _by_key(expected["reasons"]), _by_key(record["reasons"])
    for key in sorted(mine.keys() | theirs.keys()):
        if key not in theirs:
            found.append(f"reason {key}: missing from the record.")
        elif key not in mine:
            found.append(f"reason {key}: in the record but not produced by recomputing.")
        else:
            for part in ("met", "value", "line"):
                stored, recomputed = theirs[key].get(part), mine[key].get(part)
                if not _same(stored, recomputed):
                    found.append(
                        f"reason {key} {part}: the record says {stored!r}, recomputing gives {recomputed!r}."
                    )
    return found
