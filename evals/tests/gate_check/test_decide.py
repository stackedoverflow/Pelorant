import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from assay_evals.gate_check import decide, evaluate, interval, labelled_units, recheck, unit_order
from hypothesis import given, settings
from hypothesis import strategies as st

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
    record, looks = evaluate(data(better()))
    validate(record)
    assert (record["decision"], record["look"], record["units"]) == ("promote", 1, 100)
    assert len(looks) == 1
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
    assert failed["decision"] == "roll_back"
    missing = decide(data(better(), hard_checks={}))
    assert missing["decision"] == "inconclusive"
    assert reason(missing, "hard_check")["value"] == "not_run"
    held = decide(data([*better(), question(999, None, None)], hard_checks={}, state="running"))
    assert held["decision"] == "hold"


@pytest.mark.parametrize("check", ["pass", "fail"])
def test_incomplete_run_never_promotes_or_rolls_back(check: str) -> None:
    questions = [*better(), question(999, None, None)]
    record = decide(data(questions, state="incomplete", hard_checks={"cross_tenant_leaks": check}))
    assert record["decision"] in ("hold", "inconclusive")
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
    # All 50 units are the whole test set, so this is the end and there is a look.
    assert decide(data(better(50), state="running"))["units"] == 50
    questions = [*better(50), question(999, None, None)]
    waiting = decide(data(questions, state="running", hard_checks={"cross_tenant_leaks": "fail"}))
    assert (waiting["decision"], waiting["look"], waiting["units"]) == ("hold", 0, 0)
    validate(waiting)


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


def test_judge_labels_are_corrected_and_scaled() -> None:
    inputs = judged(500, 0.0, 0.0, (0.0, 1.0), max_units=500, look_every=500)
    record, looks = evaluate(inputs)
    ids = [q["question_id"] for q in inputs["questions"]]
    chosen = labelled_units(7, ids, 2000)
    assert len(chosen) == 100
    # p = 0.2 gives B = 9; a labelled unit feeds (1 / 0.2) / 9 and the rest 0.
    fed = [5 / 9 if u in chosen else 0.0 for u in unit_order(7, ids)]
    assert looks[-1].primary[:2] == pytest.approx([9 * end for end in interval(fed)], abs=1e-12)
    assert record["decision"] == "promote"


def test_judge_without_labels_or_from_the_same_family_never_gates() -> None:
    unlabelled = judged(300, 1.0, 0.0, None, label_share_bp=0)
    same_family = judged(300, 1.0, 0.0, (1.0, 0.0))
    same_family["run"]["judge_same_family"] = True
    for inputs in (unlabelled, same_family):
        record = decide(inputs)
        assert record["decision"] == "inconclusive"
        assert not reason(record, "metric_calibrated")["met"]
        assert not reason(record, "alarm_primary")["met"]


def test_a_unit_waits_for_its_label() -> None:
    record = decide(judged(300, 1.0, 1.0, None))
    assert record["decision"] == "hold"
    assert record["units"] < 30


def test_units_needed_shrinks_as_the_effect_grows() -> None:
    def needed(wins_every: int) -> int:
        questions = [question(i, 0 if i % wins_every == 0 else 1, 1) for i in range(100)]
        estimate: int = decide(data(questions, cfg=config(min_units=1000, max_units=100)))["units_needed"]
        return estimate

    assert needed(50) > needed(20) > 0


def test_rejects_what_it_cannot_judge() -> None:
    for name in ("made.up", "rerank.ndcg_change"):
        with pytest.raises(ValueError, match="gate"):
            decide(data(better(), cfg=config(primary_metric=name)))
    with pytest.raises(ValueError, match="twice"):
        decide(data([question(1, 1, 1), question(1, 1, 1)]))


def test_crossed_intervals_are_reported_and_hold() -> None:
    ids = [f"q-{i:04d}" for i in range(400)]
    early = set(unit_order(7, ids)[:100])
    # All wins, then all losses, in gate order: the early and late intervals can't both be right.
    questions = [question(i, int(q not in early), int(q in early), groups=[]) for i, q in enumerate(ids)]
    cfg = config(critical_groups=[], min_units=1000, look_every=20)
    record, looks = evaluate(data(questions, cfg=cfg, hard_checks={"cross_tenant_leaks": "not_run"}))
    assert record["decision"] == "hold"
    assert not reason(record, "interval_consistent")["met"]
    assert looks[-1].primary[0] > looks[-1].primary[1]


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
    if state == "incomplete":
        assert record["decision"] != "roll_back"
    # The order questions are listed in must not matter.
    assert decide(inputs | {"questions": questions[::-1]}) == record
