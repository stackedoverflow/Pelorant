import json
import math
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pelorant_evals.gate_check import BETS, decide, interval, is_labelled, recheck, unit_order
from pelorant_evals.gate_check.decide import units_needed

from .cases import better, config, data, question, side

SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "contracts" / "records.schema.json").read_text())


def validate(record: dict[str, Any]) -> None:
    jsonschema.validate(record, {"$ref": "#/$defs/gate_decision", "$defs": SCHEMA["$defs"]})


def reason(record: dict[str, Any], code: str, group: str | None = None) -> dict[str, Any]:
    reasons: list[dict[str, Any]] = record["reasons"]
    (found,) = [r for r in reasons if r["code"] == code and group in (None, r.get("group"))]
    return found


def judged(
    n: int, live: float, candidate: float, human: tuple[float, float] | None, **cfg: Any
) -> dict[str, Any]:
    h = human or (None, None)
    questions = [question(i, side(live, human=h[0]), side(candidate, human=h[1])) for i in range(n)]
    return data(questions, cfg=config(primary_metric="answer.complete", **cfg), judge_same_family=False)


def test_promotes_and_stops_at_the_first_look_that_qualifies() -> None:
    record = decide(data(better()))
    validate(record)
    assert (record["decision"], record["look"], record["units"]) == ("promote", 1, 100)
    assert len(record["looks"]) == 1
    assert "units_needed" not in record


def test_worse_candidate_rolls_back_on_both_alarms() -> None:
    record = decide(data([question(i, 1, i % 2) for i in range(300)]))
    assert record["decision"] == "roll_back"
    assert reason(record, "alarm_primary")["met"]
    assert reason(record, "alarm_group")["met"]
    assert not reason(record, "alarm_latency")["met"]


def test_identical_releases_end_inconclusive() -> None:
    record = decide(data([question(i, i % 2, i % 2) for i in range(300)]))
    assert (record["decision"], record["look"], record["units"]) == ("inconclusive", 3, 300)
    assert reason(record, "max_sample")["met"]
    assert "units_needed" not in record  # the mean sits on the line


def test_maximum_sample_cuts_the_stream() -> None:
    record = decide(data([question(i, 1, 1) for i in range(300)], cfg=config(max_units=150)))
    assert (record["decision"], record["units"], record["look"]) == ("inconclusive", 150, 2)


def test_slow_candidate_rolls_back_on_latency_alone() -> None:
    record = decide(data([question(i, 1, side(1, latency_ms=1001)) for i in range(200)]))
    assert record["decision"] == "roll_back"
    assert reason(record, "alarm_latency")["met"]
    assert not reason(record, "alarm_primary")["met"]
    on_budget = data([question(i, 1, side(1, latency_ms=1000)) for i in range(200)])
    assert not reason(decide(on_budget), "alarm_latency")["met"]


def test_hard_checks() -> None:
    failed = decide(data(better(), hard_checks={"cross_tenant_leaks": "fail"}))
    assert (failed["decision"], failed["look"]) == ("roll_back", 1)
    unlisted = decide(data(better(), hard_checks={"cross_tenant_leaks": "pass", "extra": "fail"}))
    assert unlisted["decision"] == "roll_back"
    missing = decide(data(better(), hard_checks={}))
    assert missing["decision"] == "inconclusive"
    assert reason(missing, "hard_check")["value"] == "not_run"


@pytest.mark.parametrize("state", ["running", "incomplete"])
def test_a_failed_hard_check_acts_before_the_first_look(state: str) -> None:
    questions = [*better(50), question(999, None, None)]
    cfg = config(look_every=100)
    waiting = data(questions, cfg=cfg, state="running", hard_checks={"cross_tenant_leaks": "fail"})
    record = decide(waiting)
    validate(record)
    assert (record["decision"], record["look"], record["units"], record["looks"]) == ("roll_back", 0, 0, [])
    assert recheck(record, waiting) == []
    stopped = decide(data(better(), state=state, hard_checks={"cross_tenant_leaks": "fail"}))
    assert stopped["decision"] == "roll_back"


def test_incomplete_run_holds_even_at_the_limit() -> None:
    record = decide(data(better(), state="incomplete", cfg=config(max_units=200)))
    assert record["decision"] == "hold"
    assert reason(record, "max_sample")["met"]
    assert not reason(record, "run_complete")["met"]


@pytest.mark.parametrize("candidate", [1, 0])
def test_unaccepted_questions_hold_whatever_the_numbers_say(candidate: int) -> None:
    record = decide(data([question(i, 1 - candidate, candidate, accepted=False) for i in range(300)]))
    assert record["decision"] == "hold"
    assert reason(record, "questions_accepted")["value"] == 300


def test_small_critical_group_is_never_a_pass() -> None:
    questions = [q | {"groups": ["unanswerable"] if i < 29 else []} for i, q in enumerate(better())]
    record = decide(data(questions))
    assert record["decision"] == "inconclusive"
    assert reason(record, "group_size") == {
        "code": "group_size",
        "met": False,
        "value": 29,
        "line": 30,
        "group": "unanswerable",
    }


def test_group_with_no_units() -> None:
    record = decide(data([q | {"groups": []} for q in better()]))
    assert reason(record, "group_above_line")["value"] == -1.0
    group = record["looks"][-1]["intervals"][1]
    assert group == {
        "series": "group",
        "group": "unanswerable",
        "units": 0,
        "mean": None,
        "lower": -1.0,
        "upper": 1.0,
        "alarm_upper": 1.0,
        "line": -0.05,
        "crossed": False,
    }
    assert not reason(record, "alarm_group")["met"]
    assert record["decision"] == "inconclusive"


def test_results_behind_a_missing_one_wait() -> None:
    questions = better()
    third = unit_order(7, [q["question_id"] for q in questions])[2]
    questions = [q | {"candidate": None} if q["question_id"] == third else q for q in questions]
    record = decide(data(questions, state="running", cfg=config(look_every=1)))
    assert (record["decision"], record["units"]) == ("hold", 2)
    # Once the run is complete, a question with one result simply doesn't count.
    assert decide(data(questions, cfg=config(look_every=1000)))["units"] == 299


def test_no_look_yet() -> None:
    assert decide(data(better(50)))["units"] == 50
    # More questions may come while it runs, so having every answer so far isn't the end.
    assert decide(data(better(50), state="running"))["looks"] == []
    waiting = decide(data([*better(50), question(999, None, None)], state="running"))
    assert (waiting["decision"], waiting["look"], waiting["units"]) == ("hold", 0, 0)
    assert "units_needed" not in waiting


def test_clusters_are_one_unit() -> None:
    record = decide(data([q | {"unit_id": f"c{i // 2}"} for i, q in enumerate(better())]))
    assert record["units"] <= 150
    assert reason(record, "min_units")["value"] == record["units"]


def test_lower_is_better_is_flipped_and_failures_are_worst() -> None:
    cfg = config(primary_metric="refusal.wrong_refusal")
    fewer_refusals = data([question(i, i % 2, 0) for i in range(300)], cfg=cfg)
    assert decide(fewer_refusals)["decision"] == "promote"
    all_failed = data([question(i, 0, side(None, failed="timeout")) for i in range(300)], cfg=cfg)
    assert decide(all_failed)["decision"] == "roll_back"


def test_failed_answers_are_not_dropped() -> None:
    record = decide(data([question(i, 1, side(1, failed="error")) for i in range(200)]))
    assert record["decision"] == "roll_back"


def test_judge_labels_are_corrected_scaled_and_clipped() -> None:
    inputs = judged(500, 0.0, 0.0, (0.0, 1.0), max_units=500, look_every=500)
    record = decide(inputs)
    order = unit_order(7, [q["question_id"] for q in inputs["questions"]])
    # p = 0.2 gives B = 9; a labelled unit feeds (1 / 0.2) / 9 and the rest 0.
    fed = [5 / 9 if is_labelled(7, u, 2000) else 0.0 for u in order]
    primary = record["looks"][-1]["intervals"][0]
    lower, upper = interval(fed)
    assert primary["lower"] == pytest.approx(min(1.0, 9 * lower), abs=1e-12)
    assert primary["upper"] == min(1.0, 9 * upper)
    assert primary["mean"] == pytest.approx(min(1.0, 9 * sum(fed) / 500), abs=1e-12)
    assert record["decision"] == "promote"
    # Nothing is known yet at the start, and B times -1 is clipped back to -1.
    empty = decide(judged(0, 0.0, 0.0, None))["looks"][0]["intervals"][0]
    assert (empty["lower"], empty["upper"], empty["alarm_upper"]) == (-1.0, 1.0, 1.0)


def test_labels_are_chosen_one_unit_at_a_time() -> None:
    ids = [f"u{i}" for i in range(20_000)]
    chosen = [u for u in ids if is_labelled(3, u, 2000)]
    assert 0.18 < len(chosen) / len(ids) < 0.22  # close to the share, not fixed to it
    assert not any(is_labelled(3, u, 0) for u in ids[:100])
    assert all(is_labelled(3, u, 10000) for u in ids[:100])


def test_judge_without_labels_or_from_the_same_family_never_gates() -> None:
    unlabelled = judged(300, 1.0, 0.0, None, label_share_bp=0)
    same_family = judged(300, 1.0, 0.0, (1.0, 0.0))
    same_family["run"]["judge_same_family"] = True
    unknown = judged(300, 1.0, 0.0, (1.0, 0.0))
    unknown["run"]["judge_same_family"] = None
    for inputs in (unlabelled, same_family, unknown):
        record = decide(inputs)
        assert record["decision"] == "inconclusive"
        assert not reason(record, "metric_calibrated")["met"]
        assert not reason(record, "alarm_primary")["met"]


def test_a_unit_waits_for_its_label() -> None:
    record = decide(judged(300, 1.0, 1.0, None))
    assert record["decision"] == "hold"
    assert record["units"] < 30


def test_units_needed_follows_the_contract_formula() -> None:
    questions = [question(i, 0 if i % 20 == 0 else 1, 1, groups=[]) for i in range(100)]
    record = decide(data(questions, cfg=config(critical_groups=[], min_units=1000, max_units=100)))
    # Five differences of 1 and ninety-five of 0, at a line of 0, counted up one unit at a time.
    growth = [5 / 100 * math.log1p(f) for f in BETS]
    total = next(n for n in range(1, 10_000) if sum(math.exp(n * g) for g in growth) / 32 >= 40)
    assert record["units_needed"] == total - 100


def test_units_needed_is_left_out_beyond_a_million() -> None:
    assert units_needed([1e-4] * 10, 0.0, 10) is not None
    assert units_needed([1e-6] * 10, 0.0, 10) is None
    assert units_needed([0.0] * 10, 0.0, 10) is None


def swing(n: int, turn: int, **cfg: Any) -> dict[str, Any]:
    """The candidate wins the first ``turn`` units in gate order and loses the rest."""
    ids = [f"q-{i:04d}" for i in range(n)]
    early = set(unit_order(7, ids)[:turn])
    questions = [question(i, int(u not in early), int(u in early), groups=[]) for i, u in enumerate(ids)]
    return data(questions, cfg=config(critical_groups=[], look_every=20, **cfg))


def test_a_crossed_interval_blocks_promotion() -> None:
    record = decide(swing(200, 100, min_units=200, max_units=200))
    assert record["decision"] == "inconclusive"
    assert reason(record, "primary_above_line")["met"]
    assert not reason(record, "interval_consistent")["met"]
    assert record["looks"][-1]["intervals"][0]["crossed"]


def test_a_crossed_interval_does_not_block_an_alarm() -> None:
    record = decide(swing(600, 100, min_units=1000))
    assert record["decision"] == "roll_back"
    assert not reason(record, "interval_consistent")["met"]
    assert reason(record, "alarm_primary")["met"]


def test_a_crossed_latency_interval_does_not_block_promotion() -> None:
    ids = [f"q-{i:04d}" for i in range(200)]
    early = set(unit_order(7, ids)[:100])
    # The candidate is better throughout, but faster only in the first hundred units.
    questions = [
        question(
            i,
            side(i % 2, latency_ms=2000 if u in early else 500),
            side(1, latency_ms=500 if u in early else 2000),
        )
        for i, u in enumerate(ids)
    ]
    cfg = config(critical_groups=[], look_every=20, min_units=200, max_units=200, latency_margin_bp=10000)
    record = decide(data(questions, cfg=cfg))
    assert record["looks"][-1]["intervals"][-1]["crossed"]
    assert reason(record, "interval_consistent")["met"]
    assert record["decision"] == "promote"


def test_an_input_that_is_not_a_gate_input_is_refused() -> None:
    inputs = data(better())
    del inputs["questions"][0]["live"]["human"]
    with pytest.raises(ValueError, match="human is missing"):
        decide(inputs)


sides = st.none() | st.builds(
    side,
    st.sampled_from([None, 0.0, 0.5, 1.0]),
    latency_ms=st.sampled_from([None, 10, 2000]),
    failed=st.sampled_from([None, None, None, "timeout"]),
    human=st.sampled_from([None, 0.0, 1.0]),
)
rows = st.lists(st.tuples(sides, sides, st.integers(0, 8), st.booleans()), max_size=40)


@settings(max_examples=60, deadline=None)
@given(
    rows,
    st.sampled_from(["running", "complete", "incomplete"]),
    st.sampled_from(["answer.correct", "answer.complete", "refusal.wrong_answer"]),
    st.sampled_from(["pass", "fail", "not_run"]),
    st.integers(1, 12),
)
def test_any_input_gives_a_valid_record(
    drawn: list[tuple[Any, Any, int, bool]], state: str, metric: str, check: str, look_every: int
) -> None:
    questions = [
        question(i, live, candidate, unit_id=f"u{unit}", accepted=accepted)
        for i, (live, candidate, unit, accepted) in enumerate(drawn)
    ]
    cfg = config(primary_metric=metric, look_every=look_every, min_units=2, max_units=6)
    inputs = data(
        questions,
        cfg=cfg,
        state=state,
        hard_checks={"cross_tenant_leaks": check},
        judge_same_family=False,
    )
    record = decide(inputs)
    validate(record)
    # Whatever the decision, recomputing it from the same results finds nothing to dispute.
    assert recheck(record, inputs) == []
    if state == "incomplete" or check == "not_run":
        assert record["decision"] != "promote"
    if check == "fail":
        assert record["decision"] == "roll_back"
    elif state == "incomplete":
        assert record["decision"] == "hold"
    # The order questions are listed in must not matter.
    assert decide(inputs | {"questions": questions[::-1]}) == record
