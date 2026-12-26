"""Runs the scenarios in chunks, resumably, and writes the run file every reported number comes from."""

import hashlib
import json
import math
import platform
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from pelorant_evals.gate import simulate as sim

SEED = 20261225


@dataclass(frozen=True, slots=True)
class Plan:
    name: str
    runs: int
    chunk_runs: int
    sizes: tuple[int, ...]
    engine_checks: int
    """Runs per scenario that also go through the real engine."""


QUICK = Plan("quick", 4000, 500, (300, 900, 2000, 4000), 3)
FULL = Plan("full", 10_000, 250, (300, 900, 2000, 5000, 10_000, 20_000), 5)

_SOURCES = (
    "interval.py",
    "order.py",
    "rules.py",
    "engine.py",
    "units.py",
    "simulate.py",
    "validate.py",
)


def settings(plan: Plan) -> dict[str, Any]:
    """Everything that decides the numbers. A run file made with other settings is never resumed."""
    code = hashlib.sha256()
    for name in _SOURCES:
        code.update((Path(__file__).parent / name).read_bytes())
    return {
        "plan": json.loads(json.dumps(asdict(plan))),
        "seed": SEED,
        "scenarios": [asdict(s) for s in sim.SCENARIOS],
        "generator": {
            "look_every": sim.LOOK_EVERY,
            "min_units": sim.MIN_UNITS,
            "cluster_sizes": [1, sim.MAX_CLUSTER],
            "right_answer_levels": list(sim.LEVELS),
            "level_weights": list(sim.LEVEL_WEIGHTS),
            "release_wobble": sim.WOBBLE,
            "critical_group_share": sim.GROUP_SHARE,
            "in_budget_share": sim.IN_BUDGET,
            "margin_bp": sim.MARGIN_BP,
            "control_t_limit": sim.T_LIMIT,
        },
        "code_sha256": code.hexdigest(),
        "numpy": np.__version__,
    }


def run_chunk(plan: Plan, index: int, chunk: int) -> dict[str, Any]:
    """One chunk of one scenario. Its seed depends only on where it sits, not on what ran before."""
    scenario = sim.SCENARIOS[index]
    rng = np.random.default_rng([SEED, index, chunk])
    runs = sim.draw(scenario, rng, plan.chunk_runs, max(plan.sizes))
    decided, promoted, control = sim.first_decisions(sim.judge_runs(scenario, runs))
    sizes: dict[str, dict[str, Any]] = {}
    for size in plan.sizes:
        looks = size // sim.LOOK_EVERY
        inside = decided < looks
        sizes[str(size)] = {
            "promote": int((inside & (promoted == 1)).sum()),
            "roll_back": int((inside & (promoted == 0)).sum()),
            "control_promote": int((control < looks).sum()),
            # Units at the decision, so the median can be taken across chunks.
            "decided_at": np.bincount(decided[inside], minlength=looks).tolist(),
        }
    out: dict[str, Any] = {"runs": plan.chunk_runs, "sizes": sizes}
    if chunk == 0:
        largest = max(plan.sizes)
        checks = []
        for row in range(plan.engine_checks):
            look = int(decided[row])
            if look < largest // sim.LOOK_EVERY:
                expected = ("promote" if promoted[row] else "roll_back", (look + 1) * sim.LOOK_EVERY)
            else:
                expected = ("inconclusive", largest)
            got = sim.through_engine(scenario, runs, row, SEED)
            checks.append({"run": row, "simulation": list(expected), "engine": list(got)})
        out["engine_checks"] = checks
    return out


def _wilson(hits: int, runs: int) -> tuple[float, float]:
    z = sim.T_LIMIT
    share = hits / runs
    centre = share + z * z / (2 * runs)
    spread = z * math.sqrt(share * (1 - share) / runs + z * z / (4 * runs * runs))
    return (centre - spread) / (1 + z * z / runs), (centre + spread) / (1 + z * z / runs)


def _figure(hits: int, runs: int, promise: float | None) -> dict[str, Any]:
    share = hits / runs
    low, high = _wilson(hits, runs)
    figure: dict[str, Any] = {
        "count": hits,
        "runs": runs,
        "rate": share,
        "standard_error": math.sqrt(share * (1 - share) / runs),
        "low": low,
        "high": high,
    }
    if promise is not None:
        # Within simulation error: the whole 95% interval is not above the promise.
        figure["promise"] = promise
        figure["held"] = low <= promise
    return figure


def summarise(plan: Plan, chunks: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    for scenario in sim.SCENARIOS:
        parts = [chunks[f"{scenario.name}/{c}"] for c in range(plan.runs // plan.chunk_runs)]
        checks += [{"scenario": scenario.name, **check} for check in parts[0]["engine_checks"]]
        runs = sum(p["runs"] for p in parts)
        for size in plan.sizes:
            cells = [p["sizes"][str(size)] for p in parts]
            total = {k: sum(c[k] for c in cells) for k in ("promote", "roll_back", "control_promote")}
            decided = np.sum([c["decided_at"] for c in cells], axis=0).cumsum()
            median = None
            if decided[-1]:
                median = int(np.searchsorted(decided, (decided[-1] + 1) // 2) + 1) * sim.LOOK_EVERY
            promise = sim.PROMISE_PROMOTION if scenario.false_promotion else None
            rows.append(
                {
                    "scenario": scenario.name,
                    "title": scenario.title,
                    "max_units": size,
                    "promote": _figure(total["promote"], runs, promise),
                    "roll_back": _figure(
                        total["roll_back"], runs, sim.PROMISE_ROLLBACK if scenario.false_rollback else None
                    ),
                    "control_promote": _figure(total["control_promote"], runs, promise),
                    "median_units_to_decide": median,
                }
            )
    held = [f["held"] for r in rows for f in (r["promote"], r["roll_back"]) if "held" in f]
    # The control proves the simulation can see a broken gate: it must break its promise clearly.
    control = [
        r["control_promote"]["low"] > sim.PROMISE_PROMOTION
        for r in rows
        if r["scenario"].startswith("identical_improve") and r["max_units"] == max(plan.sizes)
    ]
    return {
        "rows": rows,
        "engine_checks": checks,
        "all_promises_held": all(held),
        "control_failed_clearly": all(control),
        "engine_agrees": all(c["simulation"] == c["engine"] for c in checks),
    }


class Stale(ValueError):
    """The run file on disk was made with other settings or code."""


def _save(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    staged.replace(path)


def validate(
    plan: Plan,
    path: Path,
    *,
    fresh: bool = False,
    max_chunks: int | None = None,
    progress: Callable[[str], None] = lambda _: None,
) -> dict[str, Any]:
    """Run whatever the file at `path` is missing, saving after every chunk."""
    wanted = settings(plan)
    data: dict[str, Any] = {
        "kind": "gate_validation",
        "data": "measured",
        "settings": wanted,
        "started_at": datetime.now(UTC).isoformat(),
        "hardware": f"{platform.system()} {platform.machine()}",
        "seconds": 0.0,
        "chunks": {},
    }
    if path.exists() and not fresh:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("settings") != wanted:
            raise Stale(f"{path} was made with other settings or code. Use --fresh to replace it.")
    done = 0
    for index, scenario in enumerate(sim.SCENARIOS):
        for chunk in range(plan.runs // plan.chunk_runs):
            key = f"{scenario.name}/{chunk}"
            if key in data["chunks"]:
                continue
            if max_chunks is not None and done >= max_chunks:
                return data
            started = time.monotonic()
            data["chunks"][key] = run_chunk(plan, index, chunk)
            data["seconds"] += time.monotonic() - started
            done += 1
            progress(key)
            _save(path, data)
    data["finished_at"] = data.get("finished_at") or datetime.now(UTC).isoformat()
    data["summary"] = summarise(plan, data["chunks"])
    _save(path, data)
    return data
