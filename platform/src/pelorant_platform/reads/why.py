"""The plain "why" summary: sentences from contracts/why-codes.json, filled from the record."""

import json
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from pelorant_platform.core.settings import Settings

from .shapes import Sentence


@cache
def _stages(path: Path) -> dict[str, str]:
    names: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))["stages"]
    return names


def stage_name(key: str) -> str:
    """The name the screens use for a stage (contracts/words.json)."""
    return _stages(Settings.from_env().contracts_dir / "words.json").get(key, key.replace("_", " "))


def score(millionths: int) -> str:
    """Three decimals, as on the screens."""
    return f"{millionths / 1_000_000:.3f}".replace("-", "\u2212")


def _shown(name: str, value: object) -> object:
    if isinstance(value, int) and not isinstance(value, bool):
        # Scores are stored in millionths.
        return score(value) if name in ("score", "line") else f"{value:,}"
    if name in ("stage", "instead"):
        return stage_name(str(value))
    if name == "reason":
        return str(value).replace("_", " ")
    if name == "at":
        try:
            at = datetime.fromisoformat(str(value))
        except ValueError:
            return value
        return f"{at.day} {at:%b %Y, %H:%M} UTC"
    return value


@cache
def _templates(path: Path) -> dict[str, str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {code: sentence for code, sentence in data.items() if not code.startswith("_")}


def sentences(why: list[dict[str, Any]]) -> list[Sentence]:
    """In the order of why-codes.json. A code or value that is missing shows the code itself."""
    templates = _templates(Settings.from_env().contracts_dir / "why-codes.json")
    order = list(templates)
    out = []
    for entry in sorted(why, key=lambda w: order.index(w["code"]) if w["code"] in templates else len(order)):
        code = entry["code"]
        values = {name: _shown(name, value) for name, value in entry.get("values", {}).items()}
        try:
            sentence = templates[code].format_map(values)
        except KeyError, ValueError, IndexError:
            sentence = code
        out.append(Sentence(code=code, sentence=sentence))
    return out
