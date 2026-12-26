"""Where a release should refuse (contracts/eval-runs.md, "Choosing the refusal line").

One run already shows what every line would have done: with a line `t`, a question whose best
passage scored below `t` is refused, and any other keeps the result it had. So nothing is asked
again. The best line on a run's own questions always looks good on them, so the gain reported is
counted on questions that had no part in choosing the line.

Run as a module, this measures how often it says a line is clearly better when none is:
`python -m pelorant_evals.metrics.refusal_line OUT.json`.
"""

import hashlib
import json
import math
import sys
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal

import numpy as np

from .aggregate import MIN_QUESTIONS, bootstrap, wilson

Result = Literal["right", "wrong_shown", "wrongly_refused", "failed"]
PARTS = 10
# Evidence that isn't in the release's text is counted as failed whatever the release answers.
_ALWAYS_FAILS = "evidence_not_found"


@dataclass(frozen=True, slots=True)
class Question:
    """One question of the run: what it got, and what it would get if it were refused."""

    question_id: str
    unit_id: str
    score: int | None
    """The best reranker score among the packed passages, in millionths. None: no line touches it."""
    kept: Result
    if_refused: Result


def question(
    question_id: str,
    unit_id: str,
    score: int | None,
    *,
    right: bool,
    failed: str | None,
    refused: bool,
    should_refuse: bool,
) -> Question:
    kept: Result = "wrong_shown"
    if right:
        kept = "right"
    elif failed is not None:
        kept = "failed"
    elif refused and not should_refuse:
        kept = "wrongly_refused"
    # A refusal happens before the model writes, so an answer that failed in writing is a refusal too.
    if_refused: Result = "right" if should_refuse else "wrongly_refused"
    return Question(question_id, unit_id, score, kept, kept if failed == _ALWAYS_FAILS else if_refused)


@dataclass(frozen=True, slots=True)
class Counts:
    """What the run's questions get with one line. The four add up to all of them."""

    line: int
    right: int
    wrong_shown: int
    wrongly_refused: int
    failed: int


def _counts(line: int, found: Counter[str]) -> Counts:
    return Counts(line, found["right"], found["wrong_shown"], found["wrongly_refused"], found["failed"])


def table(questions: Sequence[Question], line_now: int | None) -> list[Counts]:
    """Every line that does something different, lowest first: each score, and one above the highest.

    Lines below the run's own are left out, because what it refused was never written.
    """
    scored = sorted((q for q in questions if q.score is not None), key=lambda q: q.score or 0)
    if not scored:
        return []
    top = scored[-1].score or 0
    floor = -math.inf if line_now is None else line_now
    above = top + 1 if line_now is None else max(top + 1, line_now)
    lines = sorted({q.score for q in scored if q.score is not None and q.score >= floor} | {above})
    found: Counter[str] = Counter(q.kept for q in questions)
    out, next_one = [], 0
    for line in lines:
        while next_one < len(scored) and (scored[next_one].score or 0) < line:
            found[scored[next_one].kept] -= 1
            found[scored[next_one].if_refused] += 1
            next_one += 1
        out.append(_counts(line, found))
    return out


def best(lines: Sequence[Counts]) -> Counts:
    """The most right answers; then the fewest wrong ones shown; then the lowest line."""
    return max(lines, key=lambda c: (c.right, -c.wrong_shown, -c.line))


def parts(unit_ids: Sequence[str], seed: int) -> list[set[str]]:
    """The units split into ten parts of near equal size, the same way for the same seed."""
    order = sorted(set(unit_ids), key=lambda u: hashlib.sha256(f"refusal:{seed}:{u}".encode()).hexdigest())
    return [set(order[n::PARTS]) for n in range(PARTS)]


def _held_out(questions: Sequence[Question], line_now: int | None, seed: int) -> list[float]:
    """For each unit, the change in its share of right answers when the line is chosen without it."""
    gained: dict[str, list[int]] = {}
    for held in parts([q.unit_id for q in questions], seed):
        rest = table([q for q in questions if q.unit_id not in held], line_now)
        line = best(rest).line if rest else None
        for q in questions:
            if q.unit_id not in held:
                continue
            refused = line is not None and q.score is not None and q.score < line
            after = q.if_refused if refused else q.kept
            gained.setdefault(q.unit_id, []).append((after == "right") - (q.kept == "right"))
    return [sum(v) / len(v) for _, v in sorted(gained.items())]


@dataclass(frozen=True, slots=True)
class Suggestion:
    line: int
    counts: Counts
    gain: float
    """The change in the share of right answers, each unit counted once, on held-out questions."""
    lower: float
    upper: float
    clear: bool


@dataclass(frozen=True, slots=True)
class RefusalLine:
    questions: int
    without_score: int
    lowest_line: int | None
    now: Counts
    lines: tuple[Counts, ...]
    suggested: Suggestion | None


def suggest(questions: Sequence[Question], line_now: int | None, seed: int) -> Suggestion | None:
    lines = table(questions, line_now)
    if not lines:
        return None
    chosen = best(lines)
    means = _held_out(questions, line_now, seed)
    gain = math.fsum(means) / len(means)
    if max(means) - min(means) < 1e-12:
        # Resampling identical values shows no uncertainty, which would be false (gate.md).
        low, high = wilson((gain + 1) / 2, len(means))
        lower, upper = 2 * low - 1, 2 * high - 1
    else:
        lower, upper = bootstrap(means, seed)
    right_now = sum(q.kept == "right" for q in questions)
    # Too few units say too little, as for every other interval (aggregate.py).
    clear = lower > 0 and len(means) >= MIN_QUESTIONS and chosen.right > right_now
    return Suggestion(chosen.line, chosen, gain, lower, upper, clear)


def refusal_line(questions: Sequence[Question], line_now: int | None, seed: int) -> RefusalLine:
    """`line_now` is the run's release's own line, None when it has none."""
    ids = [q.question_id for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("a question appears twice")
    ordered = sorted(questions, key=lambda q: q.question_id)
    return RefusalLine(
        len(ordered),
        sum(q.score is None for q in ordered),
        line_now,
        _counts(line_now if line_now is not None else 0, Counter(q.kept for q in ordered)),
        tuple(table(ordered, line_now)),
        suggest(ordered, line_now, seed),
    )


# How often a line is called clearly better, on made-up runs where the truth is known


@dataclass(frozen=True, slots=True)
class Scenario:
    """A kind of run. The shares are of questions that are answered rightly when kept, that should
    be refused but are answered, and, the rest, answered wrongly. A refusal turns the first into a
    wrong refusal and the second into a right one, so with equal shares and scores that say nothing
    about which is which, every line gains exactly 0 on average: the hardest case with no help."""

    name: str
    title: str
    units: int
    per_unit: int = 1
    right: float = 0.2
    should_refuse: float = 0.2
    distinct_scores: int | None = None
    same_within_unit: bool = False
    separation: float = 0.0
    """How much lower questions that should be refused score. Above 0, a line does help."""


SCENARIOS = (
    Scenario("neutral_60", "Every line exactly neutral, 60 questions", 60),
    Scenario("neutral_240", "Every line exactly neutral, 240 questions", 240),
    Scenario("neutral_900", "Every line exactly neutral, 900 questions", 900),
    Scenario("neutral_240_even", "Neutral, 45% right and 45% should refuse", 240, right=0.45, should_refuse=0.45),
    Scenario("neutral_240_few_scores", "Neutral, only 5 different scores", 240, distinct_scores=5),
    Scenario("neutral_units", "Neutral, 60 units of 4 questions that go alike", 60, per_unit=4, same_within_unit=True),
    Scenario("neutral_30", "Neutral, 30 questions", 30, right=0.45, should_refuse=0.45),
    Scenario("harmful_240", "Every line does harm, 240 questions", 240, right=0.7, should_refuse=0.1),
    Scenario("no_unanswerable_240", "No question should be refused, 240 questions", 240, right=0.7, should_refuse=0.0),
    Scenario("helps_a_little_240", "A line helps a little, 240 questions", 240, right=0.6, should_refuse=0.2, separation=1.0),
    Scenario("helps_240", "A line helps, 240 questions", 240, right=0.6, should_refuse=0.2, separation=2.5),
)  # fmt: skip


def simulate(scenario: Scenario, rng: np.random.Generator) -> list[Question]:
    out = []
    for unit in range(scenario.units):
        shared: tuple[float, float] | None = None
        for n in range(scenario.per_unit):
            drawn = (float(rng.random()), float(rng.standard_normal()))
            if scenario.same_within_unit:
                shared = shared or drawn
                drawn = (shared[0], shared[1] + 0.1 * float(rng.standard_normal()))
            kind, score = drawn
            refuse = scenario.right <= kind < scenario.right + scenario.should_refuse
            score -= scenario.separation * refuse
            if scenario.distinct_scores:
                score = float(np.clip(round(score), -2, scenario.distinct_scores - 3))
            out.append(
                question(
                    f"u{unit}-{n}",
                    f"u{unit}",
                    round(score * 1_000_000),
                    right=kind < scenario.right,
                    failed=None,
                    refused=False,
                    should_refuse=refuse,
                )
            )
    return out


def measure_false_clear(scenario: Scenario, runs: int, seed: int) -> dict[str, Any]:
    name_seed = int.from_bytes(hashlib.sha256(scenario.name.encode()).digest()[:4], "big")
    rng = np.random.default_rng([seed, name_seed])
    clear = 0
    for _ in range(runs):
        found = suggest(simulate(scenario, rng), None, int(rng.integers(2**31)))
        clear += found is not None and found.clear
    low, high = wilson(clear / runs, runs)
    return {
        **asdict(scenario),
        "a_line_helps": scenario.separation > 0,
        "runs": runs,
        "clear": clear,
        "clear_share": clear / runs,
        "clear_share_lower": low,
        "clear_share_upper": high,
    }


def main(argv: Sequence[str]) -> None:
    out, runs, seed = argv[0], int(argv[1]) if len(argv) > 1 else 2_000, 20261226
    began = time.perf_counter()
    results = []
    for scenario in SCENARIOS:
        results.append(measure_false_clear(scenario, runs, seed))
        print(f"{scenario.name:28} clear in {results[-1]['clear']:5} of {runs}", flush=True)
    record = {
        "kind": "refusal_line_validation",
        "data": "measured",
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": seed,
        "parts": PARTS,
        "min_units_to_be_clear": MIN_QUESTIONS,
        "note": "Simulated runs. Says how the method behaves, nothing about any release.",
        "seconds": round(time.perf_counter() - began),
        "results": results,
    }
    with open(out, "w", encoding="utf-8") as file:
        json.dump(record, file, indent=1)
        file.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
