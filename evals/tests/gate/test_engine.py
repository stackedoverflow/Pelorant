"""Order, buffering, scoring and the judge correction."""

import math
import random
from types import SimpleNamespace
from typing import Any

import pytest
from assay_evals.gate.engine import Gate, Look
from assay_evals.gate.estimate import units_needed
from assay_evals.gate.inputs import Result, RunInput
from assay_evals.gate.interval import Sample, lower_bound, upper_bound
from assay_evals.gate.metrics import metric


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


GROUP = [{"group": "g", "margin_bp": 500}]


def feed(helpers: SimpleNamespace, run: RunInput, results: list[Result], **options: Any) -> tuple[Gate, Look]:
    gate = Gate(run.config, run.questions)
    for result in results:
        gate.add_result(result, run.latency_ms[result.trace_id])
    return gate, gate.finish("complete")


@pytest.mark.parametrize("shuffle_seed", [1, 2, 3])
def test_completion_order_changes_nothing(helpers: SimpleNamespace, shuffle_seed: int) -> None:
    run = helpers.run_input(mixed(helpers), critical_groups=GROUP, look_every=50)
    expected_gate, expected = feed(helpers, run, run.results)
    shuffled = list(run.results)
    random.Random(shuffle_seed).shuffle(shuffled)
    gate, look = feed(helpers, run, shuffled)
    assert look == expected
    assert gate.looks == expected_gate.looks
    assert gate.entered == expected_gate.entered


def test_early_results_wait_their_turn(helpers: SimpleNamespace) -> None:
    run = helpers.run_input([helpers.WIN] * 100 + [helpers.LOSS] * 100)
    by_position = sorted(run.results, key=lambda r: r.order)
    gate = Gate(run.config, run.questions)
    for result in by_position[2:]:
        gate.add_result(result, 100)
    assert (gate.entered, gate.looks) == ([], [])
    for result in by_position[:2]:
        gate.add_result(result, 100)
    assert gate.final is not None
    assert gate.final.decision == "promote"


def test_the_order_comes_from_the_seed_alone(helpers: SimpleNamespace) -> None:
    run = helpers.run_input(mixed(helpers, 120), critical_groups=GROUP)
    first, _ = feed(helpers, run, run.results)
    other = run.model_copy(update={"config": run.config.model_copy(update={"seed": 99})})
    second, _ = feed(helpers, other, other.results)
    assert [u.unit_id for u in first.entered] != [u.unit_id for u in second.entered]
    assert sorted(u.unit_id for u in first.entered) == sorted(u.unit_id for u in second.entered)


def test_incremental_looks_equal_from_scratch_bounds(helpers: SimpleNamespace) -> None:
    result = helpers.decide(mixed(helpers, 400), critical_groups=GROUP, look_every=50, min_units=5000)
    primary = [d.difference for d in result.gate.deltas("primary")]
    low, high, alarm = -1.0, 1.0, 1.0
    for look in result.gate.looks:
        sample = Sample.of(primary[: look.units])
        low, high = max(low, lower_bound(sample)), min(high, upper_bound(sample))
        alarm = min(alarm, upper_bound(sample, 60.0))
        interval = look.intervals[0]
        assert (interval.lower, interval.upper, interval.alarm_upper) == (low, high, alarm)


def test_swapping_live_and_candidate_mirrors_every_interval(helpers: SimpleNamespace) -> None:
    units = mixed(helpers, 200)
    swapped = [
        [helpers.Q(q.candidate, q.live, q.groups, ms=(q.ms[1], q.ms[0])) for q in unit] for unit in units
    ]
    options = {"critical_groups": GROUP, "min_units": 5000, "look_every": 50}
    # An unaccepted question, first in order, holds both runs to the end: no early roll back.
    held = helpers.Q(accepted=False)
    one = helpers.decide([held, *units], **options)
    two = helpers.decide([held, *swapped], **options)
    assert len(one.gate.looks) == len(two.gate.looks) > 1
    for first, second in zip(one.gate.looks, two.gate.looks, strict=True):
        for a, b in zip(first.intervals, second.intervals, strict=True):
            assert (a.lower, a.upper, a.mean) == (-b.upper, -b.lower, pytest.approx(-b.mean))
    assert one.look.intervals[0].mean > 0


def test_a_unit_averages_its_questions_first(helpers: SimpleNamespace) -> None:
    unit = [helpers.Q(0.0, 1.0), helpers.Q(1.0, 1.0), helpers.Q(1.0, 1.0)]
    result = helpers.decide([unit] * 5)
    assert result.gate.entered[0].primary.difference == pytest.approx(1 / 3)
    assert result.interval("primary").units == 5
    assert result.look.questions == 15


def test_a_question_with_one_result_does_not_count(helpers: SimpleNamespace) -> None:
    units = [[helpers.Q(0.0, 1.0), helpers.Q(1.0, None)], helpers.Q(None, 1.0), helpers.Q(0.0, 0.0)]
    result = helpers.decide(units)
    counts = result.record()["counts"]
    assert (counts["units_entered"], counts["units_skipped"]) == (2, 1)
    assert (counts["questions_used"], counts["questions_unpaired"]) == (2, 2)
    assert sorted(d.difference for d in result.gate.deltas("primary")) == [0.0, 1.0]


@pytest.mark.parametrize("name", ["timeout", "error", "empty"])
def test_failures_score_worst_and_are_never_dropped(helpers: SimpleNamespace, name: str) -> None:
    bad = helpers.Q(1.0, 1.0, failed=(None, name))
    result = helpers.decide([bad] * 10)
    assert result.gate.deltas("primary")[0].difference == -1.0
    assert result.gate.deltas("latency")[0].difference == -1.0
    assert result.record()["counts"]["failed"] == {"live": {}, "candidate": {name: 10}}


def test_lower_is_better_metrics_are_flipped_and_failures_still_hurt(helpers: SimpleNamespace) -> None:
    options = {"primary_metric": "refusal.wrong_answer"}
    better = helpers.decide([helpers.Q(1.0, 0.0)] * 150, **options)
    assert better.look.decision == "promote"
    row = better.record()["rows"][0]
    assert (row["live"], row["candidate"], row["change"]) == (1.0, 0.0, 1.0)
    failed = helpers.decide([helpers.Q(0.0, None, failed=(None, "timeout"))] * 10, **options)
    assert failed.gate.deltas("primary")[0].difference == -1.0


def test_metrics_outside_zero_to_one_are_refused() -> None:
    with pytest.raises(ValueError, match="0 to 1"):
        metric("rerank.ndcg_change")
    with pytest.raises(ValueError, match="not in contracts"):
        metric("answer.vibes")


def test_bad_inputs_are_refused(helpers: SimpleNamespace) -> None:
    run = helpers.run_input([helpers.WIN] * 3)
    gate = Gate(run.config, run.questions)
    first = run.results[0]
    gate.add_result(first, 1)
    with pytest.raises(ValueError, match="twice"):
        gate.add_result(first, 1)
    with pytest.raises(ValueError, match="disagrees"):
        gate.add_result(run.results[1].model_copy(update={"unit_id": "other"}), 1)
    with pytest.raises(ValueError, match="latency"):
        gate.add_result(run.results[2], None)


def judged(
    h: SimpleNamespace,
    labelled_human: tuple[float, float] = (0.0, 1.0),
    share: int = 2000,
    n: int = 400,
    judge: tuple[str, str] | None = ("a", "b"),
    **options: Any,
) -> Any:
    units = [h.Q(0.0, 1.0, human=labelled_human)] * n
    return h.decide(units, primary_metric="answer.complete", label_share_bp=share, judge=judge, **options)


def test_judge_differences_are_corrected_by_the_labels(helpers: SimpleNamespace) -> None:
    # The judge says the candidate always wins; people say there is no difference.
    result = judged(helpers, labelled_human=(1.0, 1.0), min_units=400, max_units=400)
    scale = 2 / 0.2 - 1
    values = [d.difference for d in result.gate.deltas("primary")]
    labelled = [u.labelled for u in result.gate.entered]
    assert sum(labelled) == 80
    for value, is_labelled in zip(values, labelled, strict=True):
        assert value == pytest.approx((1 + (0 - 1) / 0.2 if is_labelled else 1) / scale)
    primary = result.interval("primary")
    assert primary.mean == pytest.approx(0.0, abs=1e-12)
    assert primary.lower == pytest.approx(lower_bound(Sample.of(values)) * scale)
    assert result.look.decision == "inconclusive"
    assert result.record()["correction"] == {"label_share": 0.2, "scale": scale}


def test_the_margin_is_compared_on_the_metric_scale(helpers: SimpleNamespace) -> None:
    result = judged(helpers, mode="no_worse", margin_bp=10_000 - 1)
    assert result.interval("primary").line == -0.9999
    assert result.look.decision == "promote"
    assert result.reason("metric_calibrated").value == "judge_labelled"


def test_a_unit_waits_for_its_label(helpers: SimpleNamespace) -> None:
    run = helpers.run_input(
        [helpers.Q(0.0, 1.0, human=(0.0, 1.0))] * 200,
        primary_metric="answer.complete",
        label_share_bp=2000,
        judge=("a", "b"),
    )
    gate = Gate(run.config, run.questions, judge=run.judge)
    for result in run.results:
        gate.add_result(result, 100)
    assert len(gate.entered) < 200
    assert gate.units.order[gate.units.cursor] in gate.units.chosen
    for label in run.human_scores:
        gate.add_human(label)
    assert gate.finish("complete").units >= 100


@pytest.mark.parametrize(
    ("judge", "share", "value"),
    [
        (("same", "SAME"), 2000, "judge_same_family"),
        (("a", "b"), 0, "judge_unlabelled"),
        (None, 2000, "judge_unlabelled"),
    ],
)
def test_an_uncalibrated_judge_never_promotes(
    helpers: SimpleNamespace, judge: tuple[str, str] | None, share: int, value: str
) -> None:
    result = judged(helpers, judge=judge, share=share)
    assert result.look.decision == "inconclusive"
    assert result.reason("metric_calibrated").value == value


def test_a_judge_of_the_answer_family_cannot_roll_back_either(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(1.0, 0.0, human=(1.0, 0.0))] * 400
    options = {"primary_metric": "answer.complete", "label_share_bp": 10_000}
    other = helpers.decide(units, judge=("a", "b"), **options)
    assert other.look.decision == "roll_back"
    same = helpers.decide(units, judge=("a", "a"), **options)
    assert same.look.decision == "inconclusive"
    assert not same.reason("alarm_primary").met


def test_units_needed_is_where_capital_would_reach_forty() -> None:
    values = [1.0] * 12 + [-1.0] * 8 + [0.0] * 30
    needed = units_needed(values, 0.0)
    assert needed is not None
    # Repeating the same mix that many more times is what it takes, and no fewer.
    total = len(values) + needed
    scaled = math.ceil(total / len(values))
    assert lower_bound(Sample.of(values * (scaled + 1))) > 0
    assert lower_bound(Sample.of(values * max(1, total // len(values) - 1))) <= 0


@pytest.mark.parametrize("values", [[], [-1.0, 0.0, 0.0], [0.0] * 20, [1.0] * 500])
def test_units_needed_is_left_out_when_it_says_nothing(values: list[float]) -> None:
    assert units_needed(values, 0.0) is None


def test_a_held_record_carries_the_estimate(helpers: SimpleNamespace) -> None:
    units = [helpers.WIN] * 30 + [helpers.LOSS] * 20 + [helpers.TIE_RIGHT] * 150
    result = helpers.decide(units)
    assert result.look.decision == "inconclusive"
    assert result.record()["decision"]["units_needed"] > 0
    worse = helpers.decide([helpers.TIE_RIGHT] * 200)
    assert "units_needed" not in worse.record()["decision"]
