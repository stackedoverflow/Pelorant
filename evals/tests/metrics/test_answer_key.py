import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pelorant_evals.metrics.answer_key import check, in_words, parse_key
from pelorant_evals.metrics.units import UNITS

HERE = Path(__file__).parent
ROOT = HERE.parents[2]


def _load(name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (HERE / name).read_text().splitlines()]


# Verdicts in the `cases` files were written before the code they test; `regressions` holds bugs found later.
HAND_WRITTEN = _load("answer_key_cases.jsonl") + _load("answer_key_cases_round2.jsonl")
CASES = HAND_WRITTEN + _load("answer_key_regressions.jsonl")


def test_there_are_enough_hand_written_cases() -> None:
    assert len(HAND_WRITTEN) >= 60
    assert len({c["id"] for c in CASES}) == len(CASES)
    assert all(c["rationale"] for c in CASES)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case(case: dict[str, Any]) -> None:
    verdict = check(parse_key(case["key"]), case["outcome"], case["answer"], case["question"])
    assert verdict.verdict == case["expected"], f"{case['rationale']} ({verdict.why}: read {verdict.read})"


@pytest.mark.parametrize(
    ("key", "said"),
    [
        ({"value": "3", "unit": "day"}, "3 days"),
        ({"value": "1", "unit": "day"}, "1 day"),
        ({"value": "1.5", "unit": "working day"}, "1.5 working days"),
        ({"value": "1", "unit": "person"}, "1 person"),
        ({"value": "12", "unit": "person"}, "12 people"),
        ({"value": "50", "unit": "hertz"}, "50 hertz"),
        ({"value": "40", "unit": "pence"}, "40 pence"),
        ({"value": "35", "unit": "gbp"}, "£35"),
        ({"value": "90000.50", "unit": "gbp"}, "£90,000.50"),
        ({"value": "-0.5", "unit": "gbp"}, "-£0.5"),
        ({"value": "2", "unit": "usd", "scale": "million"}, "$2 million"),
        ({"value": "1", "unit": "day", "scale": "thousand"}, "1 thousand days"),
        ({"value": "-0.5", "unit": "percent"}, "-0.5%"),
        ({"value": "1200", "unit": None}, "1,200"),
    ],
)
def test_an_amount_reads_as_a_person_writes_it(key: dict[str, Any], said: str) -> None:
    assert in_words(parse_key({"type": "number", **key})) == said


def test_a_choice_reads_as_words() -> None:
    options = {"same_day": ["same day"], "next_day": ["next day"]}
    assert in_words(parse_key({"type": "choice", "value": "same_day", "options": options})) == "same day"


def test_an_expected_refusal_is_worded_as_one_and_is_what_the_verdict_carries() -> None:
    key = parse_key({"type": "refusal", "reason": "not_in_sources"})
    assert in_words(key) == check(key, "answered", "18 weeks").expected == "Decline to answer"


def test_every_fixture_key_parses_and_its_unit_is_known() -> None:
    lines = [ln for f in ROOT.glob("fixtures/*/*/questions.*.jsonl") for ln in f.read_text().splitlines()]
    assert lines
    for line in lines:
        key = parse_key(json.loads(line)["key"])
        assert getattr(key, "unit", None) in {None, *UNITS}


ODD_TEXT = st.text(
    alphabet=st.sampled_from(list("0123456789 .,-:/£$%[]*\n'ΩµM½²abcdehimnorstwyk")), max_size=60
) | st.lists(
    st.sampled_from(
        ["not", "8", "days", "to", "between", "and", "a", "half", "may", "14", "2026", "£", "m", "-"]
    ),
    max_size=12,
).map(" ".join)


@settings(max_examples=60, deadline=None)
@given(ODD_TEXT, ODD_TEXT)
def test_the_checker_never_raises_and_only_a_match_scores(answer: str, question: str) -> None:
    for case in HAND_WRITTEN:
        if case["key"]["type"] in {"number", "date", "id"}:
            verdict = check(parse_key(case["key"]), "answered", answer, question)
            assert verdict.score == (1.0 if verdict.verdict == "right" else 0.0)
