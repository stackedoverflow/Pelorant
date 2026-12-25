"""Simulated comparisons with a known truth, to measure what the gate does (SPEC 4.7).

The data is noisy on purpose: each release draws its own answers, so identical releases still
disagree. Questions in one unit share a difficulty and a per-release wobble, so they are related.

The simulation asks the same questions of the capital as the engine, but at fixed values instead
of by bisection: `lower > line` exactly when the capital at `line` reaches the threshold. A sample
of runs also goes through the real engine, and the two must agree.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from assay_evals.gate.config import CriticalGroup, GateConfig
from assay_evals.gate.engine import Gate
from assay_evals.gate.inputs import Question, Result, Role
from assay_evals.gate.interval import ALARM_FACTOR, BET_COUNT, BETS, REJECT_AT
from assay_evals.gate.order import unit_order
from assay_evals.gate.rules import GROUP_QUESTIONS

Ints = NDArray[np.int64]
Bools = NDArray[np.bool_]

LOOK_EVERY = 100
MIN_UNITS = 100
MAX_CLUSTER = 3
LEVELS = (0.3, 0.6, 0.8)
LEVEL_WEIGHTS = (0.15, 0.15, 0.7)
WOBBLE = 0.08
GROUP_SHARE = 1 / 3
IN_BUDGET = 0.95
MARGIN_BP = 500
T_LIMIT = 1.959963984540054

# A unit of up to three questions has a difference of k / c, which is always a whole number of sixths.
_SIXTHS = 6
_VALUES = np.arange(-_SIXTHS, _SIXTHS + 1) / _SIXTHS
_OUTSIDE = len(_VALUES)
"""The bin for units outside the critical group: it adds nothing to the group's capital."""

PROMISE_PROMOTION = 0.025
PROMISE_ROLLBACK = 0.05


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    title: str
    mode: str
    effect_group: float
    """True change in the share of right answers, for units in the critical group."""
    effect_rest: float
    group: bool
    """Whether the gate treats the group as critical."""
    false_promotion: bool
    """A promotion here is a mistake, held to 2.5%."""
    false_rollback: bool
    """A rollback here is a mistake, held to 5% over all alarms."""


def _flat(name: str, title: str, mode: str, effect: float, **kinds: bool) -> Scenario:
    group = kinds.pop("group", False)
    return Scenario(name, title, mode, effect, effect, group, **kinds)


SCENARIOS: tuple[Scenario, ...] = (
    _flat(
        "identical_improve",
        "Identical releases, Improve",
        "improve",
        0.0,
        false_promotion=True,
        false_rollback=True,
    ),
    _flat(
        "identical_improve_group",
        "Identical releases, Improve, critical group",
        "improve",
        0.0,
        group=True,
        false_promotion=True,
        false_rollback=True,
    ),
    _flat(
        "margin_no_worse",
        "True change exactly -5 points, No worse",
        "no_worse",
        -0.05,
        false_promotion=True,
        false_rollback=True,
    ),
    Scenario(
        "margin_group",
        "Critical group exactly -5 points, rest +10, Improve",
        "improve",
        -0.05,
        0.10,
        True,
        True,
        False,
    ),
    _flat(
        "identical_no_worse",
        "Identical releases, No worse",
        "no_worse",
        0.0,
        false_promotion=False,
        false_rollback=True,
    ),
    Scenario(
        "harmed_group",
        "Critical group -20 points, rest +15, Improve",
        "improve",
        -0.20,
        0.15,
        True,
        True,
        False,
    ),
    *(
        _flat(
            f"gain_{p}",
            f"True gain of {p} points, Improve",
            "improve",
            p / 100,
            false_promotion=False,
            false_rollback=False,
        )
        for p in (1, 2, 5, 10)
    ),
)


@dataclass(frozen=True, slots=True)
class Runs:
    """Simulated runs, one row each, one column per unit in gate order."""

    sizes: Ints
    """Questions in the unit."""
    in_group: Bools
    live: Ints
    """Right answers per question: runs x units x MAX_CLUSTER, 0 or 1."""
    candidate: Ints
    live_fast: Ints
    candidate_fast: Ints


def draw(scenario: Scenario, rng: np.random.Generator, runs: int, units: int) -> Runs:
    shape = (runs, units)
    sizes = rng.integers(1, MAX_CLUSTER + 1, shape)
    in_group = rng.random(shape) < GROUP_SHARE
    level = np.asarray(LEVELS)[np.searchsorted(np.cumsum(LEVEL_WEIGHTS)[:-1], rng.random(shape))]
    effect = np.where(in_group, scenario.effect_group, scenario.effect_rest)
    asked = np.arange(MAX_CLUSTER) < sizes[..., None]

    def answers(chance: NDArray[np.float64] | float) -> Ints:
        per_question = np.asarray(chance)[..., None] if np.ndim(chance) else chance
        return ((rng.random((runs, units, MAX_CLUSTER)) < per_question) & asked).astype(np.int64)

    def wobble() -> NDArray[np.float64]:
        return np.where(rng.random(shape) < 0.5, -WOBBLE, WOBBLE)

    live = answers(level + wobble())
    candidate = answers(level + wobble() + effect)
    return Runs(sizes, in_group, live, candidate, answers(IN_BUDGET), answers(IN_BUDGET))


def _sixths(candidate: Ints, live: Ints, sizes: Ints) -> Ints:
    return np.asarray((candidate.sum(axis=2) - live.sum(axis=2)) * (_SIXTHS // sizes), dtype=np.int64)


def _counts(bins: Ints, looks: int) -> Ints:
    """How many units of each difference each run has seen by each look: runs x looks x bins."""
    runs, width = bins.shape[0], _OUTSIDE + 1
    offset = (np.arange(runs)[:, None] * looks + np.arange(bins.shape[1]) // LOOK_EVERY) * width
    tally = np.bincount((offset + bins).ravel(), minlength=runs * looks * width)
    return np.asarray(tally.reshape(runs, looks, width).cumsum(axis=1), dtype=np.int64)


def _reaches(counts: Ints, m: float, threshold: float, sign: int = 1) -> Bools:
    """Whether capital at `m` is at least `threshold`, on the differences times `sign`."""
    table = np.zeros((_OUTSIDE + 1, BET_COUNT))
    table[:_OUTSIDE] = np.log1p(np.outer((sign * _VALUES - m) / (1.0 + m), BETS))
    logs = counts @ table
    top = logs.max(axis=2)
    capital = top + np.log(np.exp(logs - top[..., None]).mean(axis=2))
    return np.asarray(capital >= math.log(threshold), dtype=np.bool_)


def _ever(flags: Bools) -> Bools:
    return np.asarray(np.logical_or.accumulate(flags, axis=1), dtype=np.bool_)


def _t_above(counts: Ints, line: float) -> Bools:
    """The control: an ordinary one-sided t-test, repeated at every look as if it were the only one."""
    seen = counts[..., :_OUTSIDE]
    n = seen.sum(axis=2)
    safe = np.maximum(n, 2)
    mean = (seen @ _VALUES) / safe
    variance = np.maximum(seen @ _VALUES**2 - safe * mean**2, 0.0) / (safe - 1)
    return np.asarray((n >= 2) & (mean - T_LIMIT * np.sqrt(variance / safe) > line), dtype=np.bool_)


@dataclass(frozen=True, slots=True)
class Outcomes:
    """Per run and look: what would be decided if the look were the first decisive one."""

    promote: Bools
    roll_back: Bools
    control_promote: Bools


def judge_runs(scenario: Scenario, runs: Runs) -> Outcomes:
    looks = runs.sizes.shape[1] // LOOK_EVERY
    margin = MARGIN_BP / 10_000
    line = 0.0 if scenario.mode == "improve" else -margin
    primary = _sixths(runs.candidate, runs.live, runs.sizes) + _SIXTHS
    latency = _sixths(runs.candidate_fast, runs.live_fast, runs.sizes) + _SIXTHS
    primary_counts = _counts(primary, looks)
    alarm_at = ALARM_FACTOR * (2 + scenario.group)

    promote = _ever(_reaches(primary_counts, line, REJECT_AT))
    alarm = _reaches(primary_counts, -line, alarm_at, sign=-1)
    alarm |= _reaches(_counts(latency, looks), margin, alarm_at, sign=-1)
    enough = (np.arange(1, looks + 1) * LOOK_EVERY >= MIN_UNITS)[None, :]
    control = _t_above(primary_counts, line)
    if scenario.group:
        group_counts = _counts(np.where(runs.in_group, primary, _OUTSIDE), looks)
        questions = np.where(runs.in_group, runs.sizes, 0).cumsum(axis=1)[:, LOOK_EVERY - 1 :: LOOK_EVERY]
        enough = enough & (questions >= GROUP_QUESTIONS)
        promote &= _ever(_reaches(group_counts, -margin, REJECT_AT))
        alarm |= _reaches(group_counts, margin, alarm_at, sign=-1)
        control &= _t_above(group_counts, -margin)
    return Outcomes(promote & enough, _ever(alarm), control & enough)


def first_decisions(outcomes: Outcomes) -> tuple[Ints, Ints, Ints]:
    """For each run: the look of the first decision (or the look count), whether it promoted, and
    the first look at which the control promoted."""
    looks = outcomes.promote.shape[1]

    def first(flags: Bools) -> Ints:
        return np.where(flags.any(axis=1), flags.argmax(axis=1), looks)

    rolled, promoted = first(outcomes.roll_back), first(outcomes.promote)
    # At the same look the alarm wins, as in the decision table.
    promoted_first = (promoted < rolled).astype(np.int64)
    return np.minimum(rolled, promoted), promoted_first, first(outcomes.control_promote)


def engine_config(scenario: Scenario, units: int, seed: int) -> GateConfig:
    return GateConfig(
        schema_version=1,
        mode="improve" if scenario.mode == "improve" else "no_worse",
        primary_metric="answer.correct",
        margin_bp=MARGIN_BP,
        critical_groups=[CriticalGroup(group="critical", margin_bp=MARGIN_BP)] if scenario.group else [],
        max_units=units,
        min_units=MIN_UNITS,
        look_every=LOOK_EVERY,
        seed=seed,
        latency_budget_ms=1000,
        latency_margin_bp=MARGIN_BP,
        cost_budget_nano_per_answer=0,
        label_share_bp=0,
        hard_checks=[],
    )


def engine_inputs(
    config: GateConfig, runs: Runs, row: int
) -> tuple[list[Question], Iterable[tuple[Result, int]]]:
    """One simulated run as the engine would receive it."""
    units = runs.sizes.shape[1]
    # Name the units so that the engine's hash order is the simulation's column order.
    names = unit_order(config.seed, [f"u{i:06d}" for i in range(units)])
    questions = [
        Question(
            question_id=f"{names[u]}-{q}",
            unit_id=names[u],
            groups=["critical"] if runs.in_group[row, u] else [],
            accepted=True,
        )
        for u in range(units)
        for q in range(int(runs.sizes[row, u]))
    ]
    position = {name: u for u, name in enumerate(names)}

    def results() -> Iterable[tuple[Result, int]]:
        roles: tuple[tuple[Role, Ints, Ints], ...] = (
            ("live", runs.live, runs.live_fast),
            ("candidate", runs.candidate, runs.candidate_fast),
        )
        for question in questions:
            u, q = position[question.unit_id], int(question.question_id.rsplit("-", 1)[1])
            for role, right, fast in roles:
                result = Result(
                    run_id="sim",
                    question_id=question.question_id,
                    unit_id=question.unit_id,
                    order=u,
                    release_role=role,
                    trace_id=f"{question.question_id}-{role}",
                    scores={"answer.correct": float(right[row, u, q])},
                    groups=question.groups,
                    failed=None,
                )
                yield result, 500 if fast[row, u, q] else 1500

    return questions, results()


def through_engine(scenario: Scenario, runs: Runs, row: int, seed: int) -> tuple[str, int]:
    """The real engine's decision and units for one simulated run."""
    config = engine_config(scenario, runs.sizes.shape[1], seed)
    questions, results = engine_inputs(config, runs, row)
    gate = Gate(config, questions)
    for result, latency in results:
        gate.add_result(result, latency)
    look = gate.finish("complete")
    return look.decision, look.units
