"""The record against its schema, the configuration lock, and `pelorant gate`."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import jsonschema
import pytest
from pelorant_evals.cli import app
from pelorant_evals.gate import decide
from pelorant_evals.gate.config import GateConfig, config_sha256
from pydantic import ValidationError
from typer.testing import CliRunner, Result

SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "contracts" / "records.schema.json").read_text())


def check(instance: object, name: str) -> None:
    schema = {"$defs": SCHEMA["$defs"], "$ref": f"#/$defs/{name}"}
    jsonschema.validate(instance, schema, format_checker=jsonschema.FormatChecker())


def test_the_input_and_the_record_match_their_schemas(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(0.0, 1.0, ("g", "a", "other"))] * 40 + [helpers.TIE_RIGHT] * 260
    result = helpers.run(
        units,
        critical_groups=[{"group": "g", "margin_bp": 500}, {"group": "a", "margin_bp": 0}],
        required=["leaks"],
        hard_checks={"leaks": "not_run"},
    )
    check(result.input, "gate_input")
    check(result.record, "gate_decision")
    assert result.record == decide(result.input)
    assert result.record["config_sha256"] == config_sha256(GateConfig.model_validate(result.input["config"]))
    assert result.record["decision_id"] == "decision-1"
    assert [look["units"] for look in result.record["looks"]] == [100, 200, 300]
    # The contract's order, with groups in the config's order rather than sorted.
    assert [(r["code"], r.get("group")) for r in result.record["reasons"]] == [
        ("primary_above_line", None),
        ("group_above_line", "g"),
        ("group_size", "g"),
        ("group_above_line", "a"),
        ("group_size", "a"),
        ("min_units", None),
        ("hard_check", "leaks"),
        ("metric_calibrated", None),
        ("questions_accepted", None),
        ("alarm_primary", None),
        ("alarm_group", "g"),
        ("alarm_group", "a"),
        ("alarm_latency", None),
        ("max_sample", None),
        ("run_complete", None),
        ("interval_consistent", None),
    ]
    assert all({"value", "line"} <= r.keys() for r in result.record["reasons"])
    for look in result.record["looks"]:
        assert [(i["series"], i.get("group")) for i in look["intervals"]] == [
            ("primary", None),
            ("group", "g"),
            ("group", "a"),
            ("latency", None),
        ]
    assert result.reason("run_complete") == {"code": "run_complete", "met": True, "value": None, "line": None}
    # Forty wins and then only ties: the early lower end ends up above the later upper end.
    consistent = result.reason("interval_consistent")
    assert consistent == {"code": "interval_consistent", "met": False, "value": None, "line": None}
    json.dumps(result.record, allow_nan=False)


def test_the_config_hash_is_canonical_and_refuses_decimals(helpers: SimpleNamespace) -> None:
    config = GateConfig.model_validate(helpers.config())
    reordered = GateConfig.model_validate(dict(reversed(list(helpers.config().items()))))
    assert config_sha256(config) == config_sha256(reordered)
    assert config_sha256(config) != config_sha256(GateConfig.model_validate(helpers.config(seed=8)))
    for bad in (500.0, 500.5, "500", True):
        with pytest.raises(ValidationError):
            GateConfig.model_validate(helpers.config(margin_bp=bad))
    with pytest.raises(ValidationError):
        GateConfig.model_validate(helpers.config(extra=1))
    group = {"group": "g", "margin_bp": 0}
    with pytest.raises(ValidationError, match="once"):
        GateConfig.model_validate(helpers.config(critical_groups=[group, group]))


def test_hash_of_composed_and_decomposed_names_is_the_same(helpers: SimpleNamespace) -> None:
    composed = GateConfig.model_validate(helpers.config(hard_checks=["caf\u00e9"]))
    decomposed = GateConfig.model_validate(helpers.config(hard_checks=["cafe\u0301"]))
    assert composed.hard_checks != decomposed.hard_checks
    assert config_sha256(composed) == config_sha256(decomposed)


def write(folder: Path, built: dict[str, Any]) -> Path:
    path = folder / "input.json"
    path.write_text(json.dumps(built))
    return path


def cli(*args: object) -> Result:
    return CliRunner().invoke(app, ["gate", *map(str, args)])


@pytest.mark.parametrize(
    ("unit", "code", "decision"),
    [("WIN", 0, "promote"), ("TIE_RIGHT", 3, "inconclusive"), ("LOSS", 4, "roll_back")],
)
def test_exit_codes_and_the_record_on_disk(
    helpers: SimpleNamespace, tmp_path: Path, unit: str, code: int, decision: str
) -> None:
    built = helpers.gate_input([getattr(helpers, unit)] * 150)
    path = write(tmp_path, built)
    out = cli(path)
    assert out.exit_code == code, out.output
    record = json.loads((tmp_path / "input.decision.json").read_text())
    assert record == decide(built)
    assert record["decision"] == decision
    assert "primary_above_line" in out.output
    assert cli(path).exit_code == code


def test_a_changed_config_is_refused_after_the_first_result(helpers: SimpleNamespace, tmp_path: Path) -> None:
    units = [helpers.TIE_RIGHT] * 140 + [helpers.Q(missing=("live",))]
    assert cli(write(tmp_path, helpers.gate_input(units, state="running"))).exit_code == 3
    changed = helpers.gate_input(units, state="running", margin_bp=900)
    out = cli(write(tmp_path, changed))
    assert out.exit_code == 1
    assert "locked at the first result" in out.output


def test_a_run_with_no_results_is_not_locked_yet(helpers: SimpleNamespace, tmp_path: Path) -> None:
    units = [helpers.Q(missing=("live", "candidate"))] * 3
    cli(write(tmp_path, helpers.gate_input(units, state="running")))
    assert not (tmp_path / "input.gate-lock.json").exists()


def test_a_final_decision_cannot_be_changed(helpers: SimpleNamespace, tmp_path: Path) -> None:
    assert cli(write(tmp_path, helpers.gate_input([helpers.WIN] * 150))).exit_code == 0
    out = cli(write(tmp_path, helpers.gate_input([helpers.LOSS] * 150)))
    assert out.exit_code == 1
    assert "already decided as promote" in out.output
    out = cli(write(tmp_path, helpers.gate_input([helpers.LOSS] * 150, state="incomplete")))
    assert out.exit_code == 1


def test_a_hard_check_that_fails_later_overrules_a_promotion_for_good(
    helpers: SimpleNamespace, tmp_path: Path
) -> None:
    won = [helpers.WIN] * 150
    assert cli(write(tmp_path, helpers.gate_input(won))).exit_code == 0
    assert cli(write(tmp_path, helpers.gate_input(won, hard_checks={"leaks": "fail"}))).exit_code == 4
    out = cli(write(tmp_path, helpers.gate_input(won)))
    assert out.exit_code == 1
    assert "already decided as roll_back" in out.output


def test_bad_files_are_errors_not_decisions(tmp_path: Path) -> None:
    path = tmp_path / "input.json"
    path.write_text("{}")
    assert cli(path).exit_code == 1
    assert cli(tmp_path / "missing.json").exit_code == 1


def test_help_lists_the_exit_codes() -> None:
    out = cli("--help")
    for words in ("0 promote", "1 error", "3 hold or inconclusive", "4 roll back"):
        assert words in " ".join(out.output.split())
