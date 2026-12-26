"""Order, blocking, scoring, the judge correction and the estimate."""

import copy
import json
import math
import random
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pelorant_evals.gate import decide
from pelorant_evals.gate.estimate import units_needed
from pelorant_evals.gate.interval import BETS, Sample, lower_bound, upper_bound
from pelorant_evals.gate.metrics import metric
from pelorant_evals.gate.order import label_bucket

GOLDEN = Path(__file__).resolve().parents[3] / "contracts" / "golden"
GROUP = [{"group": "g", "margin_bp": 500}]


def mixed(h: SimpleNamespace, n: int = 300, seed: int = 3) -> list[Any]:
    rng = random.Random(seed)
    return [
        [
            h.Q(
                float(rng.random() < 0.6),
                float(rng.random() < 0.75),
                groups=("g",) if i % 3 == 0 else (),
                ms=(rng.randint(900, 1020), rng.randint(900, 1020)),
            )
            for _ in range(1 + i % 3)
        ]
        for i in range(n)
    ]


@pytest.mark.parametrize("shuffle_seed", [1, 2, 3])
def test_the_order_of_the_input_changes_nothing(helpers: SimpleNamespace, shuffle_seed: int) -> None:
    built = helpers.gate_input(mixed(helpers), critical_groups=GROUP, look_every=50)
    shuffled = copy.deepcopy(built)
    random.Random(shuffle_seed).shuffle(shuffled["questions"])
    assert decide(shuffled) == decide(built)


def test_results_arriving_one_by_one_never_change_an_earlier_look(helpers: SimpleNamespace) -> None:
    built = helpers.gate_input(mixed(helpers), critical_groups=GROUP, look_every=25, min_units=5000)
    final = decide(built)
    arrival = list(range(len(built["questions"])))
    random.Random(5).shuffle(arrival)
    seen: list[Any] = []
    for share in (0.5, 0.9, 0.98, 1.0):
        snapshot = copy.deepcopy(built)
        snapshot["run"]["state"] = "running" if share < 1 else "complete"
        for index in arrival[int(share * len(arrival)) :]:
            snapshot["questions"][index]["candidate"] = None
        looks = decide(snapshot)["looks"]
        assert looks[: len(seen)] == seen
        seen = looks
    assert seen == final["looks"]


def test_a_canary_takes_sessions_as_they_come_and_new_ones_never_change_a_look(
    helpers: SimpleNamespace,
) -> None:
    built = helpers.gate_input(mixed(helpers), look_every=25, min_units=5000, state="running")
    built["run"]["stage"] = "canary"
    # Listed in an order that isn't the hash order, or this test would prove nothing.
    built["questions"].sort(key=lambda q: q["question_id"], reverse=True)
    seen: list[Any] = []
    for share in (0.3, 0.6, 1.0):
        early = copy.deepcopy(built)
        early["questions"] = built["questions"][: int(share * len(built["questions"]))]
        record = decide(early)
        assert record["decision"] == "hold"
        assert len(record["looks"]) > len(seen)
        assert record["looks"][: len(seen)] == seen
        seen = record["looks"]


def test_results_that_arrived_early_wait_their_turn(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(missing=("live",)), *[helpers.WIN] * 199]
    record = decide(helpers.gate_input(units, state="running"))
    assert (record["units"], record["looks"]) == (0, [])


def test_the_order_comes_from_the_seed(helpers: SimpleNamespace) -> None:
    built = helpers.gate_input(mixed(helpers), min_units=5000, look_every=25)
    other = copy.deepcopy(built)
    other["config"]["seed"] = 99
    assert decide(built)["looks"][0] != decide(other)["looks"][0]


def test_looks_carry_the_running_best_of_each_bound(helpers: SimpleNamespace) -> None:
    units = [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)] * 100
    random.Random(2).shuffle(units)
    result = helpers.run(units, look_every=20, min_units=5000, critical_groups=GROUP)
    values = [c - live for live, c in units]
    low, high, alarm = -1.0, 1.0, 1.0
    for index, look in enumerate(result.record["looks"]):
        sample = Sample.of(values[: look["units"]])
        low, high = max(low, lower_bound(sample)), min(high, upper_bound(sample))
        alarm = min(alarm, upper_bound(sample, 60.0))
        interval = result.interval("primary", look=index)
        assert (interval["lower"], interval["upper"], interval["alarm_upper"]) == (low, high, alarm)
        assert interval["mean"] == pytest.approx(math.fsum(values[: look["units"]]) / look["units"])


def test_swapping_live_and_candidate_mirrors_every_interval(helpers: SimpleNamespace) -> None:
    units = mixed(helpers, 200)
    swapped = [
        [helpers.Q(q.candidate, q.live, q.groups, ms=(q.ms[1], q.ms[0])) for q in unit] for unit in units
    ]
    options = {"critical_groups": GROUP, "min_units": 5000, "look_every": 50}
    # An unaccepted question, first in order, holds both runs to the end: no early roll back.
    held = helpers.Q(accepted=False)
    one = helpers.run([held, *units], **options)
    two = helpers.run([held, *swapped], **options)
    assert len(one.record["looks"]) == len(two.record["looks"]) > 1
    for first, second in zip(one.record["looks"], two.record["looks"], strict=True):
        for a, b in zip(first["intervals"], second["intervals"], strict=True):
            assert (a["lower"], a["upper"]) == (-b["upper"], -b["lower"])
            assert a["mean"] == pytest.approx(-b["mean"])
    assert one.interval("primary")["mean"] > 0


def test_a_unit_averages_its_questions_first(helpers: SimpleNamespace) -> None:
    unit = [helpers.Q(0.0, 1.0), helpers.Q(1.0, 1.0), helpers.Q(1.0, 1.0)]
    primary = helpers.run([unit] * 5).interval("primary")
    assert primary["units"] == 5
    assert primary["mean"] == pytest.approx(1 / 3)


def test_a_null_unit_id_means_the_question_is_its_own_unit(helpers: SimpleNamespace) -> None:
    built = helpers.gate_input([helpers.WIN] * 100)
    for question in built["questions"]:
        question["question_id"], question["unit_id"] = question["unit_id"], None
    assert decide(built) == decide(helpers.gate_input([helpers.WIN] * 100))


@pytest.mark.parametrize("name", ["timeout", "error", "empty"])
def test_failures_score_worst_and_are_never_dropped(helpers: SimpleNamespace, name: str) -> None:
    bad = helpers.Q(1.0, None, failed=(None, name))
    assert helpers.run([bad] * 10).interval("primary")["mean"] == -1.0


def test_lower_is_better_metrics_are_flipped_and_failures_still_hurt(helpers: SimpleNamespace) -> None:
    options = {"primary_metric": "refusal.wrong_answer"}
    assert helpers.run([helpers.Q(1.0, 0.0)] * 150, **options).record["decision"] == "promote"
    failed = helpers.run([helpers.Q(0.0, 0.0, failed=(None, "timeout"))] * 10, **options)
    assert failed.interval("primary")["mean"] == -1.0


def test_metrics_outside_zero_to_one_are_refused() -> None:
    with pytest.raises(ValueError, match="0 to 1"):
        metric("rerank.ndcg_change")
    with pytest.raises(ValueError, match="not in contracts"):
        metric("answer.vibes")


def test_bad_inputs_are_refused(helpers: SimpleNamespace) -> None:
    built = helpers.gate_input([helpers.WIN] * 3)
    changes: list[tuple[str, Any]] = [("score", 1.5), ("score", float("nan")), ("latency_ms", -1.0)]
    for key, value in changes:
        bad = copy.deepcopy(built)
        bad["questions"][0]["live"][key] = value
        with pytest.raises(ValueError, match=key):
            decide(bad)
    twice = copy.deepcopy(built)
    twice["questions"].append(twice["questions"][0])
    with pytest.raises(ValueError, match="twice"):
        decide(twice)
    vague = copy.deepcopy(built)
    vague["run"]["decided_at"] = "2026-12-25T00:00:00"
    with pytest.raises(ValueError, match="time zone"):
        decide(vague)


def test_label_buckets_match_the_golden_vectors() -> None:
    for case in json.loads((GOLDEN / "order.json").read_text()):
        assert {u: label_bucket(case["seed"], u) for u in case["units"]} == case["label_bucket"]


@pytest.mark.parametrize("extra", [0, 1])
def test_a_unit_is_labelled_when_its_bucket_is_below_the_share(helpers: SimpleNamespace, extra: int) -> None:
    # The unit first in order, with a share exactly at its bucket (not labelled) and one above it.
    bucket = label_bucket(7, helpers.names(1)[0])
    options = {"primary_metric": "answer.complete", "same_family": False}
    result = helpers.run([helpers.Q(0.0, 1.0)], label_share_bp=bucket + extra, **options)
    assert result.record["units"] == 1 - extra


JUDGED: dict[str, Any] = {"primary_metric": "answer.complete", "label_share_bp": 2000, "same_family": False}


def test_judge_differences_are_corrected_by_the_labels(helpers: SimpleNamespace) -> None:
    # The judge says the candidate always wins; people say there is no difference.
    units = [helpers.Q(0.0, 1.0, human=(1.0, 1.0))] * 400
    result = helpers.run(units, look_every=400, **JUDGED)
    count = sum(helpers.labelled(name) for name in helpers.names(400))
    # Z is 1 when unlabelled and 1 + (0 - 1) / 0.2 = -4 when labelled.
    z = [1.0] * (400 - count) + [-4.0] * count
    primary = result.interval("primary")
    assert primary["mean"] == pytest.approx(math.fsum(z) / 400)
    fed = Sample.of([v / 9.0 for v in z])
    assert primary["lower"] == pytest.approx(max(-1.0, lower_bound(fed) * 9))
    assert primary["upper"] == pytest.approx(min(1.0, upper_bound(fed) * 9))
    assert result.reason("metric_calibrated") == {
        "code": "metric_calibrated",
        "met": True,
        "value": "judge",
        "line": None,
    }


def test_labels_on_units_not_chosen_are_ignored(helpers: SimpleNamespace) -> None:
    kept = [
        helpers.Q(0.0, 1.0, human=(0.0, 1.0) if helpers.labelled(n) else (1.0, 0.0))
        for n in helpers.names(300)
    ]
    result = helpers.run(kept, **JUDGED)
    assert result.interval("primary")["mean"] == 1.0
    assert result.record["decision"] == "promote"


@pytest.mark.parametrize("state", ["running", "complete", "incomplete"])
def test_a_missing_label_blocks_in_every_state(helpers: SimpleNamespace, state: str) -> None:
    first = next(i for i, n in enumerate(helpers.names(300)) if helpers.labelled(n))
    units = [helpers.Q(0.0, 1.0, human=(0.0, 1.0))] * 300
    units[first] = helpers.Q(0.0, 1.0, human=(0.0, None))
    result = helpers.run(units, state=state, **JUDGED)
    assert result.record["units"] == (first if state != "running" else 0)
    assert result.record["decision"] == "hold"


def test_a_failed_answer_needs_no_human_score(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(0.0, None, failed=(None, "timeout"), human=(0.0, None))] * 300
    assert helpers.run(units, **JUDGED).record["units"] > 0


@pytest.mark.parametrize(("same_family", "share"), [(True, 10_000), (None, 10_000), (False, 0)])
@pytest.mark.parametrize("candidate", [0.0, 1.0])
def test_a_judge_that_may_not_gate_neither_promotes_nor_alarms(
    helpers: SimpleNamespace, same_family: bool | None, share: int, candidate: float
) -> None:
    unit = helpers.Q(1.0 - candidate, candidate, human=(1.0 - candidate, candidate))
    options = {"primary_metric": "answer.complete", "label_share_bp": share, "same_family": same_family}
    result = helpers.run([unit] * 300, **options)
    assert result.record["decision"] == "inconclusive"
    assert not result.reason("metric_calibrated")["met"]
    assert not result.reason("alarm_primary")["met"]
    if not share:
        assert result.interval("primary")["mean"] == 2 * candidate - 1


def test_a_judge_from_another_family_can_roll_back(helpers: SimpleNamespace) -> None:
    unit = helpers.Q(1.0, 0.0, human=(1.0, 0.0))
    options = {**JUDGED, "label_share_bp": 10_000}
    assert helpers.run([unit] * 300, **options).record["decision"] == "roll_back"


def test_the_margin_is_shown_on_the_metric_scale(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(1.0, 1.0, human=(1.0, 1.0))] * 300
    result = helpers.run(units, mode="no_worse", margin_bp=9000, look_every=300, **JUDGED)
    primary = result.interval("primary")
    assert primary["line"] == -0.9
    assert primary["lower"] == pytest.approx(lower_bound(Sample.of([0.0] * 300)) * 9)
    assert result.record["decision"] == "promote"


def smallest_total(values: list[float], line: float) -> int:
    """The contract's definition, searched one unit at a time."""
    growth = [math.fsum(math.log1p(f * (v - line) / (1 + line)) for v in values) / len(values) for f in BETS]
    total = 1
    while math.fsum(math.exp(total * g) for g in growth) / len(growth) < 40:
        total += 1
    return total


@pytest.mark.parametrize("line", [0.0, -0.05])
def test_units_needed_is_the_smallest_total_minus_the_units_entered(line: float) -> None:
    values = [1.0] * 12 + [-1.0] * 8 + [0.0] * 30
    total = smallest_total(values, line)
    assert units_needed(values, line, 60) == total - 60
    assert units_needed(values, line, total + 5) == 1


@pytest.mark.parametrize(
    "values",
    [[], [-1.0, 0.0, 0.0], [0.0] * 20, [1.0] * 1003 + [-1.0] * 997],
    ids=["none", "behind", "on the line", "past a million"],
)
def test_units_needed_is_left_out_when_it_says_nothing(values: list[float]) -> None:
    assert units_needed(values, 0.0, len(values)) is None


def test_the_million_limit_is_on_the_estimate_not_the_total() -> None:
    values = [1.0] * 1003 + [-1.0] * 997
    # The total needed is past a million, but with enough units already in, what is left is not.
    estimate = units_needed(values, 0.0, 1_000_000)
    assert estimate is not None
    assert estimate + 1_000_000 > 1_000_000 >= estimate


def test_the_estimate_counts_entered_units_and_needs_an_unmet_line(helpers: SimpleNamespace) -> None:
    units = [helpers.WIN] * 30 + [helpers.LOSS] * 20 + [helpers.TIE_RIGHT] * 150
    random.Random(1).shuffle(units)
    skipped = [helpers.Q(None, None)] * 40
    unmet = helpers.run([*units, *skipped])
    assert unmet.record["decision"] == "inconclusive"
    values = [c - live for live, c in units]
    assert unmet.record["units_needed"] == smallest_total(values, 0.0) - 240
    # Held for another reason, with the line already met.
    met = helpers.run([helpers.WIN] * 100, min_units=500)
    assert met.record["decision"] == "inconclusive"
    assert "units_needed" not in met.record


def test_a_corrected_bound_past_minus_one_still_fires_at_a_line_of_minus_one(
    helpers: SimpleNamespace,
) -> None:
    # Unchosen units score -1. On chosen ones the judge says +1 and people say -1, so Z = -9.
    units = [
        helpers.Q(0.0, 1.0, human=(1.0, 0.0)) if helpers.labelled(n) else helpers.Q(1.0, 0.0)
        for n in helpers.names(400)
    ]
    result = helpers.run(units, mode="no_worse", margin_bp=10_000, look_every=400, **JUDGED)
    assert result.record["decision"] == "roll_back"
    alarm = result.reason("alarm_primary")
    # The record shows the clipped value, which on its own would not be below the line.
    assert (alarm["met"], alarm["value"], alarm["line"]) == (True, -1.0, -1.0)
