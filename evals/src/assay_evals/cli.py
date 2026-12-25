"""The `assay` command. Each part adds its own subcommand here."""

import typer

app = typer.Typer(no_args_is_help=True, help="Assay: evals and the release gate.")


@app.callback()
def main() -> None:
    """Keep subcommand mode even while only one command exists."""
