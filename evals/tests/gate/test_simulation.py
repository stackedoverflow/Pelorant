"""The simulation that measures the gate has to be able to see a broken one."""

import json
from pathlib import Path

import numpy as np
import pytest
from pelorant_evals.gate import simulate as sim
from pelorant_evals.gate.validate import Plan, Stale, validate

BY_NAME = {s.name: s for s in sim.SCENARIOS}


def test_identical_releases_still_give_noisy_differences() -> None:
    runs = sim.draw(BY_NAME["identical_improve"], np.random.default_rng(1), 20, 1000)
    difference = (runs.candidate.sum(axis=2) - runs.live.sum(axis=2)) / runs.sizes
    assert 0.3 < (difference != 0).mean() < 0.8
    assert abs(difference.mean()) < 0.01


@pytest.mark.parametrize("name", ["gain_10", "margin_no_worse", "harmed_group"])
def test_the_drawn_effect_is_the_stated_one(name: str) -> None:
    scenario = BY_NAME[name]
    runs = sim.draw(scenario, np.random.default_rng(2), 100, 1000)
    difference = (runs.candidate.sum(axis=2) - runs.live.sum(axis=2)) / runs.sizes
    for members, effect in ((runs.in_group, scenario.effect_group), (~runs.in_group, scenario.effect_rest)):
        assert difference[members].mean() == pytest.approx(effect, abs=0.01)


@pytest.mark.parametrize("name", ["identical_improve_group", "harmed_group", "gain_10", "margin_no_worse"])
def test_the_simulation_agrees_with_the_real_engine(name: str) -> None:
    scenario = BY_NAME[name]
    runs = sim.draw(scenario, np.random.default_rng(3), 6, 600)
    decided, promoted, _ = sim.first_decisions(sim.judge_runs(scenario, runs))
    for row in range(6):
        expected = ("inconclusive", 600)
        if decided[row] < 6:
            expected = ("promote" if promoted[row] else "roll_back", (int(decided[row]) + 1) * 100)
        assert sim.through_engine(scenario, runs, row, 11) == expected


def test_the_repeated_t_test_promotes_identical_releases_far_too_often() -> None:
    scenario = BY_NAME["identical_improve"]
    runs = sim.draw(scenario, np.random.default_rng(4), 1000, 2000)
    decided, promoted, control = sim.first_decisions(sim.judge_runs(scenario, runs))
    assert ((decided < 20) & (promoted == 1)).mean() <= sim.PROMISE_PROMOTION
    assert (control < 20).mean() > 3 * sim.PROMISE_PROMOTION


TINY = Plan("tiny", 40, 20, (200, 300), 1)


def test_a_stopped_validation_resumes_to_the_same_numbers(tmp_path: Path) -> None:
    whole = validate(TINY, tmp_path / "whole.json")
    path = tmp_path / "parts.json"
    partial = validate(TINY, path, max_chunks=3)
    assert "summary" not in partial
    assert len(json.loads(path.read_text())["chunks"]) == 3
    resumed = validate(TINY, path)
    assert resumed["chunks"] == whole["chunks"]
    assert resumed["summary"] == whole["summary"]
    assert resumed["summary"]["engine_agrees"]


def test_a_run_file_from_other_settings_is_not_resumed(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    validate(TINY, path, max_chunks=1)
    with pytest.raises(Stale):
        validate(Plan("tiny", 60, 20, (200, 300), 1), path)
    assert validate(Plan("tiny", 20, 20, (200,), 1), path, fresh=True)["summary"]
