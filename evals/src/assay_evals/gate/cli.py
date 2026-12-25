"""`assay gate`: decide a results file, keep the lock, and write the record."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from assay_evals.gate.config import FinalDecision, LockError, record_final, take_lock
from assay_evals.gate.engine import evaluate
from assay_evals.gate.inputs import RunInput
from assay_evals.gate.record import build_record
from assay_evals.gate.rules import Decision
from assay_evals.gate.validate import FULL, QUICK, Stale, validate

EXIT: dict[Decision, int] = {"promote": 0, "hold": 3, "inconclusive": 3, "roll_back": 4}
EXIT_ERROR = 1

GATE_HELP = """Decide whether a candidate release can replace the live one.

Exit codes: 0 promote; 1 error (bad file, changed configuration, changed final decision);
2 wrong command line; 3 hold or inconclusive; 4 roll back."""

_WORDS = {
    "promote": "Promote",
    "hold": "Hold: the live release stays",
    "inconclusive": "Inconclusive: the live release stays",
    "roll_back": "Roll back",
}


def _number(value: float | str | None) -> str:
    if value is None:
        return "-"
    return f"{value:+.4f}" if isinstance(value, float) else str(value)


def _describe(record: dict[str, Any]) -> str:
    decision = record["decision"]
    lines = [f"{_WORDS[decision['decision']]} (look {decision['look']}, {decision['units']} units)"]
    if "units_needed" in decision:
        lines.append(
            f"Estimate: about {decision['units_needed']} more units would settle the primary metric."
        )
    for reason in decision["reasons"]:
        alarm = reason["code"].startswith("alarm_")
        mark = ("FIRED" if reason["met"] else "quiet") if alarm else ("met" if reason["met"] else "not met")
        where = f" [{reason['group']}]" if "group" in reason else ""
        against = "" if reason["line"] is None else f" against {reason['line']:g}"
        lines.append(f"  {mark:8} {reason['code']}{where}: {_number(reason['value'])}{against}")
    return "\n".join(lines)


def gate(
    results: Annotated[Path, typer.Argument(help="The run's results file (JSON).")],
    record: Annotated[Path | None, typer.Option(help="Where to write the decision record.")] = None,
    lock: Annotated[Path | None, typer.Option(help="The configuration lock file for this run.")] = None,
) -> None:
    now = datetime.now(UTC)
    try:
        raw = results.read_bytes()
        run = RunInput.model_validate_json(raw)
        record = record or results.with_suffix(".decision.json")
        lock = lock or results.with_suffix(".gate-lock.json")
        # The first result locks the settings, so an empty run stays editable.
        held = take_lock(lock, run.run_id, run.config, now) if run.results else None
        state, look = evaluate(run)
        if held is not None:
            if look.decision in ("promote", "roll_back", "inconclusive"):
                final = FinalDecision(decision=look.decision, look=look.look, units=look.units)
                record_final(lock, held, final)
            elif held.final is not None:
                raise LockError(f"This run was already decided as {held.final.decision}. Start a new run.")
        output = build_record(state, run, look, now)
        output["inputs_sha256"] = hashlib.sha256(raw).hexdigest()
        record.write_text(json.dumps(output, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, LockError) as error:
        typer.echo(f"The gate could not decide. {error}", err=True)
        raise typer.Exit(EXIT_ERROR) from error
    typer.echo(_describe(output))
    typer.echo(f"Record written to {record}")
    raise typer.Exit(EXIT[look.decision])


def _percent(figure: dict[str, Any]) -> str:
    mark = "" if "held" not in figure else (" ok" if figure["held"] else " BROKEN")
    return f"{100 * figure['rate']:5.1f} ±{100 * figure['standard_error']:3.1f}{mark}"


def table(summary: dict[str, Any]) -> str:
    """Rates in percent, each with its simulation standard error."""
    lines = [
        f"{'scenario':24} {'units':>6} {'promote':>16} {'roll back':>16} {'t-test control':>18} {'median':>7}"
    ]
    for row in summary["rows"]:
        lines.append(
            f"{row['scenario']:24} {row['max_units']:6} {_percent(row['promote']):>16} "
            f"{_percent(row['roll_back']):>16} {_percent(row['control_promote']):>18} "
            f"{row['median_units_to_decide'] or '-':>7}"
        )
    agreed = sum(c["simulation"] == c["engine"] for c in summary["engine_checks"])
    lines.append(
        f"Real engine agrees with the simulation on {agreed} of {len(summary['engine_checks'])} runs."
    )
    lines.append(f"Every promise held: {summary['all_promises_held']}.")
    lines.append(f"The t-test control failed clearly: {summary['control_failed_clearly']}.")
    return "\n".join(lines)


def _default_run_file(mode: str) -> Path:
    root = next(p for p in Path(__file__).resolve().parents if (p / "contracts").is_dir())
    return root / "evals" / "runs" / "gate-validation" / f"{mode}.json"


def validate_gate(
    full: Annotated[bool, typer.Option("--full/--quick", help="Quick takes about a minute.")] = False,
    out: Annotated[Path | None, typer.Option(help="The run file. An unfinished one is resumed.")] = None,
    fresh: Annotated[bool, typer.Option(help="Discard the run file and start again.")] = False,
) -> None:
    """Measure the gate on simulated releases whose true difference is known.

    Exit codes: 0 every promise held, the control failed and the engine agreed; 1 otherwise."""
    plan = FULL if full else QUICK
    path = out or _default_run_file(plan.name)
    try:
        data = validate(plan, path, fresh=fresh, progress=lambda key: typer.echo(f"done {key}", err=True))
    except (OSError, Stale) as error:
        typer.echo(f"The validation could not run. {error}", err=True)
        raise typer.Exit(EXIT_ERROR) from error
    summary = data["summary"]
    typer.echo(table(summary))
    typer.echo(f"Run file: {path} ({data['seconds']:.0f} s of simulation)")
    if not (summary["all_promises_held"] and summary["control_failed_clearly"] and summary["engine_agrees"]):
        raise typer.Exit(EXIT_ERROR)
