"""Eval runs (`contracts/eval-runs.md`): ask each release the test set, look, stop, report.

This library knows nothing about the platform. It takes something that asks (`Asker`) and
something that stores (`Store`).
"""

from pelorant_evals.run.questions import Line, default_config, parse_line, set_version
from pelorant_evals.run.report import build
from pelorant_evals.run.runner import (
    PASSING,
    PAUSES,
    Asker,
    Ended,
    Item,
    Plan,
    Reply,
    Result,
    Role,
    Stop,
    Store,
    classify,
    execute,
    gate_input,
    unavailable,
)

__all__ = [
    "PASSING",
    "PAUSES",
    "Asker",
    "Ended",
    "Item",
    "Line",
    "Plan",
    "Reply",
    "Result",
    "Role",
    "Stop",
    "Store",
    "build",
    "classify",
    "default_config",
    "execute",
    "gate_input",
    "parse_line",
    "set_version",
    "unavailable",
]
