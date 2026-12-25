import copy
from typing import Any

import pytest
from assay_evals.gate_check import decide, recheck

from .cases import better, config, data, question


def inputs() -> dict[str, Any]:
    return data([question(i, i % 2, i % 2 if i % 13 else 1 - i % 2) for i in range(260)])


@pytest.mark.parametrize(
    "case",
    [
        inputs(),
        data(better()),
        data(better(250), state="running", cfg=config(min_units=1000)),
        data([*better(50), question(999, None, None)], state="running"),
        data([]),
    ],
    ids=["inconclusive", "promote", "end of test set", "no look yet", "empty"],
)
def test_an_honest_record_holds_up(case: dict[str, Any]) -> None:
    assert recheck(decide(case), case) == []


def test_later_results_do_not_change_a_past_decision() -> None:
    before = data([*better(150), *(question(i, None, None) for i in range(150, 300))], state="running")
    assert recheck(decide(before), data(better())) == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("decision", "promote"),
        ("units", 150),
        ("units", 5000),
        ("look", 9),
        ("config_sha256", "0" * 64),
        ("units_needed", 1),
    ],
)
def test_a_changed_field_is_listed(field: str, value: object) -> None:
    case = inputs()
    record = decide(case) | {field: value}
    assert any(line.startswith(f"{field}:") for line in recheck(record, case))


def test_changed_reasons_are_listed() -> None:
    case = inputs()
    record = copy.deepcopy(decide(case))
    record["reasons"][0]["value"] += 1e-6
    removed = record["reasons"].pop()
    record["reasons"].append(dict(record["reasons"][1]))
    found = recheck(record, case)
    assert any("primary_above_line value" in line for line in found)
    assert any(f"reason {removed['code']}: missing" in line for line in found)
    assert any("(repeated)" in line for line in found)


def test_changed_results_are_noticed() -> None:
    case = inputs()
    record = decide(case)
    for q in case["questions"][:40]:
        q["candidate"]["score"], q["live"]["score"] = 1, 0
    assert recheck(record, case)
