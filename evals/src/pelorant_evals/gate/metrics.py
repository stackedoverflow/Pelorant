"""Reads the one list of metrics, `contracts/metrics.json`."""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

Direction = Literal["higher", "lower"]
Scorer = Literal["code", "judge"]


@dataclass(frozen=True, slots=True)
class Metric:
    name: str
    better: Direction
    scored_by: Scorer

    @property
    def worst(self) -> float:
        """What a timeout, error or empty answer scores, so that a failure never helps."""
        return 0.0 if self.better == "higher" else 1.0


@cache
def _catalogue() -> dict[str, dict[str, object]]:
    for folder in Path(__file__).resolve().parents:
        path = folder / "contracts" / "metrics.json"
        if path.is_file():
            loaded: dict[str, dict[str, object]] = json.loads(path.read_text(encoding="utf-8"))["metrics"]
            return loaded
    raise FileNotFoundError("contracts/metrics.json was not found. Run from a checkout of the repository.")


def metric(name: str) -> Metric:
    entry = _catalogue().get(name)
    if entry is None:
        raise ValueError(f"Metric {name!r} is not in contracts/metrics.json, so the gate can't use it.")
    if entry["range"] != [0, 1]:
        # Differences must lie in [-1, 1]; a wider range would break the interval's guarantee.
        raise ValueError(f"The gate needs a metric scored from 0 to 1, and {name!r} is not.")
    better: Direction = "higher" if entry["better"] == "higher" else "lower"
    scored_by: Scorer = "code" if entry["scored_by"] == "code" else "judge"
    return Metric(name, better, scored_by)
