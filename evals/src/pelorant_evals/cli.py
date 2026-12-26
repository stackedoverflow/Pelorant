"""The `pelorant` command. Each part adds its own subcommand here."""

import typer

from pelorant_evals.gate.cli import GATE_HELP, gate, validate_gate
from pelorant_evals.run.cli import compare, evaluate, resume

app = typer.Typer(no_args_is_help=True, help="Pelorant: evals and the release gate.")
app.command("gate", help=GATE_HELP)(gate)
app.command("validate-gate")(validate_gate)
app.command("eval")(evaluate)
app.command("compare")(compare)
app.command("continue")(resume)


@app.callback()
def main() -> None:
    """Keep subcommand mode even while only one command exists."""
