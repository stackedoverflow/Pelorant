"""Finds domains and loads their files without judging them."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

SETS = ("dev", "sealed", "regression", "adversarial")
REPO = Path(__file__).resolve().parents[4]
FIXTURES = REPO / "fixtures"


def find_domains(paths: list[str]) -> list[Path]:
    if paths:
        return [Path(p).resolve() for p in paths]
    return sorted(p.parent for p in FIXTURES.glob("*/*/facts.yaml") if p.parent.parent.name != "build")


def load_ledger(domain: Path) -> Any:
    return yaml.safe_load((domain / "facts.yaml").read_text(encoding="utf-8"))


def question_files(domain: Path) -> list[tuple[str, Path]]:
    return [(path.name.split(".")[1], path) for path in sorted(domain.glob("questions.*.jsonl"))]


@dataclass
class Line:
    path: Path
    number: int
    data: Any
    error: str = ""


def read_jsonl(path: Path) -> list[Line]:
    out = []
    for number, text in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        if not text.strip():
            continue
        try:
            out.append(Line(path, number, json.loads(text)))
        except json.JSONDecodeError as error:
            out.append(Line(path, number, None, f"not valid JSON: {error.msg}"))
    return out
