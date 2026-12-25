"""The record against its schema, the configuration lock, and `assay gate`."""

import json
from pathlib import Path
from types import SimpleNamespace

import jsonschema
import pytest
from assay_evals.cli import app
from assay_evals.gate.config import GateConfig, config_sha256
from assay_evals.gate.inputs import RunInput
from pydantic import ValidationError
from typer.testing import CliRunner, Result

SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "contracts" / "records.schema.json").read_text())


def check(instance: object, name: str) -> None:
    schema = {"$defs": SCHEMA["$defs"], "$ref": f"#/$defs/{name}"}
    jsonschema.validate(instance, schema, format_checker=jsonschema.FormatChecker())


def test_the_record_matches_the_schema_and_explains_itself(helpers: SimpleNamespace) -> None:
    units = [helpers.Q(0.0, 1.0, ("g", "other"))] * 40 + [helpers.TIE_RIGHT] * 260
    result = helpers.decide(
        units,
        critical_groups=[{"group": "g", "margin_bp": 500}],
        hard_checks_required=["leaks"],
        hard_checks={"leaks": "not_run"},
    )
    record = result.record()
    check(record["decision"], "gate_decision")
    check(record["config"], "gate_config")
    for row in record["rows"]:
        check(row, "report_row")
    assert [row["group"] for row in record["rows"]] == ["all", "g", "other"]
    assert record["seed"] == 7
    # Every look of a finished run says it is finished, not still running.
    for look in record["looks"]:
        assert next(r for r in look["reasons"] if r["code"] == "run_complete")["value"] == "complete"
    assert record["decision"]["config_sha256"] == config_sha256(result.run.config)
    assert [look["units"] for look in record["looks"]] == [100, 200, 300]
    codes = [r["code"] for r in record["decision"]["reasons"]]
    assert codes == [
        "primary_above_line", "group_above_line", "group_size", "min_units", "hard_check",
        "metric_calibrated", "questions_accepted", "alarm_primary", "alarm_group",
        "alarm_latency", "max_sample", "run_complete", "interval_consistent",
    ]  # fmt: skip
    for look in record["looks"]:
        assert [r["code"] for r in look["reasons"]] == codes
        assert {i["scope"] for i in look["intervals"]} == {"primary", "latency", "group"}
    assert len(record["units"]) == 300
    json.dumps(record, allow_nan=False)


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


def write(folder: Path, run: RunInput) -> Path:
    path = folder / "results.json"
    path.write_text(run.model_dump_json())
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
    path = write(tmp_path, helpers.run_input([getattr(helpers, unit)] * 150))
    out = cli(path)
    assert out.exit_code == code, out.output
    record = json.loads((tmp_path / "results.decision.json").read_text())
    assert record["decision"]["decision"] == decision
    assert len(record["inputs_sha256"]) == 64
    assert "primary_above_line" in out.output
    assert cli(path).exit_code == code


def test_a_changed_config_is_refused_after_the_first_result(helpers: SimpleNamespace, tmp_path: Path) -> None:
    partial = helpers.run_input([helpers.TIE_RIGHT] * 150, state="running")
    assert cli(write(tmp_path, partial)).exit_code == 3
    changed = helpers.run_input([helpers.TIE_RIGHT] * 150, state="running", margin_bp=900)
    out = cli(write(tmp_path, changed))
    assert out.exit_code == 1
    assert "locked at the first result" in out.output


def test_a_run_with_no_results_is_not_locked_yet(helpers: SimpleNamespace, tmp_path: Path) -> None:
    empty = helpers.run_input([helpers.WIN] * 3, state="running")
    cli(write(tmp_path, empty.model_copy(update={"results": []})))
    assert not (tmp_path / "results.gate-lock.json").exists()


def test_a_final_decision_cannot_be_changed(helpers: SimpleNamespace, tmp_path: Path) -> None:
    assert cli(write(tmp_path, helpers.run_input([helpers.WIN] * 150))).exit_code == 0
    out = cli(write(tmp_path, helpers.run_input([helpers.LOSS] * 150)))
    assert out.exit_code == 1
    assert "already decided as promote" in out.output
    out = cli(write(tmp_path, helpers.run_input([helpers.LOSS] * 150, state="incomplete")))
    assert out.exit_code == 1


def test_bad_files_are_errors_not_decisions(tmp_path: Path) -> None:
    path = tmp_path / "results.json"
    path.write_text("{}")
    assert cli(path).exit_code == 1
    assert cli(tmp_path / "missing.json").exit_code == 1


def test_help_lists_the_exit_codes() -> None:
    out = cli("--help")
    for words in ("0 promote", "1 error", "3 hold or inconclusive", "4 roll back"):
        assert words in " ".join(out.output.split())
