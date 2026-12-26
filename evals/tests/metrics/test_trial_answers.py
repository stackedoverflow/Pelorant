"""Real answers from the model trial, held at the verdicts a person has checked."""

import json
from pathlib import Path

import pytest
from pelorant_evals.metrics.answer_key import check, parse_key
from pelorant_evals.metrics.records import Outcome

TRIAL = Path(__file__).parents[2] / "runs" / "trial"
# Every other answer is right.
NOT_RIGHT = {
    "answers-none-30.json": {
        "0005": "wrong",
        "0107": "wrong",
        "0178": "wrong",
        "0136": "wrong",
        "0098": "wrong",
    },
    "answers-low-10.json": {"0005": "wrong"},
}


@pytest.mark.parametrize("name", NOT_RIGHT)
def test_real_answers_keep_their_verdicts(name: str) -> None:
    results = json.loads((TRIAL / name).read_text())["results"]
    got = {}
    for row in results:
        outcome: Outcome = "refused" if row["answer"].strip() == "NOT_IN_SOURCES" else "answered"
        verdict = check(parse_key(row["key"]), outcome, row["answer"], row["question"])
        if verdict.verdict != "right":
            got[row["question_id"][-4:]] = str(verdict.verdict)
    assert len(results) == int(name.split("-")[-1].removesuffix(".json"))
    assert got == NOT_RIGHT[name]
