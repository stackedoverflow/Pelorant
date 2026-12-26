import json
import random
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pelorant_evals.metrics.refusal_line import (
    PARTS,
    Counts,
    Question,
    Scenario,
    best,
    parts,
    question,
    refusal_line,
    simulate,
)


def asked(
    name: str,
    score: int | None,
    *,
    unit: str | None = None,
    right: bool = False,
    failed: str | None = None,
    refused: bool = False,
    should_refuse: bool = False,
) -> Question:
    return question(
        name,
        unit or name,
        score,
        right=right,
        failed=failed,
        refused=refused,
        should_refuse=should_refuse,
    )


def random_run(rng: random.Random, line_now: int | None) -> list[dict[str, Any]]:
    """Raw facts about each question, as a trace and a result would give them."""
    out = []
    for n in range(rng.randrange(1, 60)):
        score = None if rng.random() < 0.15 else rng.randrange(0, rng.choice((3, 12, 1_000_000)))
        should_refuse = rng.random() < 0.3
        below = score is not None and line_now is not None and score < line_now
        refused = below or (score is None and rng.random() < 0.5) or rng.random() < 0.1
        broke = None
        if rng.random() < 0.1:
            broke = "evidence_not_found" if rng.random() < 0.4 else "timeout"
            if broke == "timeout" and below:
                broke = None  # refused before anything that could time out
        right = broke is None and (
            refused == should_refuse if refused else not should_refuse and rng.random() < 0.6
        )
        out.append(
            {
                "name": f"q{n:02}",
                "unit": f"u{n // rng.choice((1, 3))}",
                "score": score,
                "should_refuse": should_refuse,
                "refused": refused,
                "failed": broke,
                "right": right,
            }
        )
    return out


def recount(raw: list[dict[str, Any]], line: int) -> Counts:
    """One line, question by question, as the contract words it."""
    right = shown = wrongly = failed = 0
    for q in raw:
        result_failed = q["failed"]
        refused, is_right = q["refused"], q["right"]
        if q["score"] is not None and q["score"] < line and result_failed != "evidence_not_found":
            refused, is_right, result_failed = True, q["should_refuse"], None
        if is_right:
            right += 1
        elif result_failed:
            failed += 1
        elif refused and not q["should_refuse"]:
            wrongly += 1
        else:
            shown += 1
    return Counts(line, right, shown, wrongly, failed)


def test_every_line_matches_a_slow_recount_on_random_runs() -> None:
    rng = random.Random(7)
    checked = 0
    for _ in range(600):
        line_now = None if rng.random() < 0.5 else rng.randrange(0, 12)
        raw = random_run(rng, line_now)
        made = [
            asked(q["name"], q["score"], unit=q["unit"], right=q["right"], failed=q["failed"],
                  refused=q["refused"], should_refuse=q["should_refuse"])
            for q in raw
        ]  # fmt: skip
        found = refusal_line(made, line_now, seed=rng.randrange(1000))
        scores = [q["score"] for q in raw if q["score"] is not None]
        wanted: list[int] = []
        if scores:
            floor = -1 if line_now is None else line_now
            above = max(max(scores) + 1, floor)
            wanted = sorted({s for s in scores if s >= floor} | {above})
        assert [c.line for c in found.lines] == wanted
        for counts in found.lines:
            assert counts == recount(raw, counts.line), (line_now, counts.line)
            assert counts.right + counts.wrong_shown + counts.wrongly_refused + counts.failed == len(raw)
            checked += 1
        assert found.now == recount(raw, line_now if line_now is not None else 0)
        assert found.without_score == sum(q["score"] is None for q in raw)
        if wanted:
            assert found.suggested is not None
            every = [recount(raw, line) for line in wanted]
            top = sorted(every, key=lambda c: (-c.right, c.wrong_shown, c.line))[0]
            assert (found.suggested.line, found.suggested.counts) == (top.line, top)
    assert checked > 3_000


def test_equal_scores_move_together_and_the_line_itself_is_answered() -> None:
    made = [
        asked("a", 5, should_refuse=True),
        asked("b", 5, right=True),
        asked("c", 9, right=True),
    ]
    found = refusal_line(made, None, 1)
    assert [(c.line, c.right) for c in found.lines] == [(5, 2), (9, 2), (10, 1)]
    assert (found.lines[0].wrong_shown, found.lines[1].wrongly_refused) == (1, 1)


def test_a_tie_shows_fewer_wrong_answers_then_takes_the_lowest() -> None:
    assert best([Counts(1, 3, 2, 0, 0), Counts(2, 3, 1, 1, 0), Counts(3, 3, 1, 1, 0)]).line == 2
    assert best([Counts(1, 3, 2, 0, 0), Counts(2, 2, 0, 3, 0)]).line == 1


def test_all_scores_equal_give_two_lines() -> None:
    made = [asked(f"q{n}", 700, right=n % 2 == 0, should_refuse=n % 4 == 1) for n in range(40)]
    found = refusal_line(made, None, 3)
    assert [c.line for c in found.lines] == [700, 701]
    assert found.lines[0] == Counts(700, found.now.right, found.now.wrong_shown, 0, 0)
    assert (found.lines[1].right, found.lines[1].wrongly_refused) == (10, 30)
    assert found.suggested is not None
    assert (found.suggested.line, found.suggested.gain, found.suggested.clear) == (700, 0.0, False)


def test_one_question_can_never_be_clear() -> None:
    found = refusal_line([asked("a", 3, should_refuse=True)], None, 0)
    assert found.suggested is not None
    # Refusing it is right here, but there is nothing else to choose the line from.
    assert (found.suggested.line, found.suggested.counts.right) == (4, 1)
    assert (found.suggested.gain, found.suggested.clear) == (0.0, False)
    assert found.suggested.lower < 0 < found.suggested.upper


def test_a_real_gain_on_too_few_units_is_not_called_clear() -> None:
    def run(n: int) -> list[Question]:
        # Every question that should be refused scores 1, every answerable one 2.
        return [
            asked(f"q{i:02}", 1 if i % 2 else 2, right=not i % 2, should_refuse=bool(i % 2)) for i in range(n)
        ]

    for n, clear in ((20, False), (60, True)):
        suggested = refusal_line(run(n), None, 5).suggested
        assert suggested is not None
        assert (suggested.line, suggested.counts.right, suggested.gain) == (2, n, 0.5)
        assert suggested.lower > 0
        assert suggested.clear is clear


def test_with_nothing_to_refuse_no_line_is_better() -> None:
    made = [asked(f"q{n:02}", n * 1000, right=n % 3 > 0) for n in range(90)]
    suggested = refusal_line(made, None, 2).suggested
    assert suggested is not None
    # Refusing the one wrong answer at the bottom shows one wrong answer fewer, and gets no more right.
    assert (suggested.line, suggested.counts.right, suggested.clear) == (1000, 60, False)
    assert suggested.gain <= 0


def test_nothing_scored_gives_no_line() -> None:
    made = [asked("a", None, refused=True), asked("b", None, right=True)]
    found = refusal_line(made, 400, 1)
    assert (found.lines, found.suggested, found.without_score, found.lowest_line) == ((), None, 2, 400)
    assert (found.now.right, found.now.wrongly_refused) == (1, 1)
    assert refusal_line([], None, 1).lines == ()


def test_a_run_with_a_line_judges_no_lower_one() -> None:
    made = [
        asked("low", 100, refused=True, should_refuse=True, right=True),
        asked("mid", 500, right=True),
        asked("high", 900, should_refuse=True),
    ]
    found = refusal_line(made, 300, 1)
    assert found.lowest_line == 300
    assert [c.line for c in found.lines] == [500, 900, 901]
    assert found.now == Counts(300, 2, 1, 0, 0)
    # Every question was refused by the run: the one line left is the run's own.
    everything = [asked("low", 100, refused=True, should_refuse=True, right=True)]
    assert [c.line for c in refusal_line(everything, 300, 1).lines] == [300]


def test_failures_stay_unless_the_line_refuses_before_they_happen() -> None:
    made = [
        asked("late", 10, failed="timeout"),
        asked("missing", 10, failed="evidence_not_found"),
        asked("early", None, failed="embed_failed"),
    ]
    found = refusal_line(made, None, 1)
    assert [(c.failed, c.wrongly_refused) for c in found.lines] == [(3, 0), (2, 1)]


def test_the_parts_keep_a_unit_together_and_follow_the_seed() -> None:
    units = [f"u{n // 4}" for n in range(200)]
    made = parts(units, 1)
    assert len(made) == PARTS
    assert sorted(u for part in made for u in part) == sorted(set(units))
    assert {len(part) for part in made} == {5}
    assert made == parts(list(reversed(units)), 1) != parts(units, 2)


def test_the_gain_is_not_counted_on_the_questions_that_chose_the_line() -> None:
    """Scores that say nothing: the best line still looks good on its own run, and is worth nothing."""
    rng = np.random.default_rng(3)
    in_sample, held_out = [], []
    for seed in range(200):
        made = simulate(Scenario("t", "t", 60), rng)
        found = refusal_line(made, None, seed)
        assert found.suggested is not None
        in_sample.append((found.suggested.counts.right - found.now.right) / len(made))
        held_out.append(found.suggested.gain)
    assert np.mean(in_sample) > 0.03
    assert np.mean(held_out) < 0.01


def test_units_count_once_however_many_questions_they_hold() -> None:
    def made(copies: int) -> list[Question]:
        return [
            asked(f"u{u}-{n}", 1 if u % 2 else 2, unit=f"u{u}", right=not u % 2, should_refuse=bool(u % 2))
            for u in range(40)
            for n in range(copies if u % 2 else 1)
        ]

    one, many = (refusal_line(made(n), None, 9).suggested for n in (1, 5))
    assert one is not None
    assert many is not None
    assert (one.gain, one.lower, one.upper) == (many.gain, many.lower, many.upper)
    assert many.counts.right == 20 + 20 * 5


def test_the_same_run_gives_the_same_answer_in_any_order() -> None:
    rng = random.Random(3)
    made = [
        asked(f"q{n:03}", rng.randrange(100), right=rng.random() < 0.5, should_refuse=rng.random() < 0.3)
        for n in range(80)
    ]
    shuffled = random.Random(4).sample(made, len(made))
    assert refusal_line(made, None, 11) == refusal_line(shuffled, None, 11)
    with pytest.raises(ValueError, match="twice"):
        refusal_line([made[0], made[0]], None, 1)


def test_240_questions_take_well_under_a_second() -> None:
    rng = random.Random(1)
    made = [
        asked(
            f"q{n:03}", rng.randrange(1_000_000), right=rng.random() < 0.6, should_refuse=rng.random() < 0.2
        )
        for n in range(240)
    ]
    began = time.perf_counter()
    refusal_line(made, None, 1)
    assert time.perf_counter() - began < 0.5


RUN = Path(__file__).parents[2] / "runs" / "refusal-line" / "false-clear.json"


def test_the_recorded_false_clear_rates_cover_at_least_1000_runs_each() -> None:
    record = json.loads(RUN.read_text(encoding="utf-8"))
    assert (record["kind"], record["data"], record["parts"]) == ("refusal_line_validation", "measured", PARTS)
    for found in record["results"]:
        assert found["runs"] >= 1000, found["name"]
        if not found["a_line_helps"]:
            assert found["clear_share"] <= 0.05, found["name"]
