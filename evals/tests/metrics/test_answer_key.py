import json
from pathlib import Path
from typing import Any

import pytest
from assay_evals.metrics.answer_key import check, parse_key
from assay_evals.metrics.units import UNITS
from hypothesis import given, settings
from hypothesis import strategies as st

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
