"""The plain "why" summary: sentences from contracts/why-codes.json, filled from the record."""

import json
from functools import cache
from pathlib import Path
from typing import Any

from assay_platform.core.settings import Settings

from .shapes import Sentence

# Stored in millionths; shown as the number people compare.
_MILLIONTHS = ("score", "line")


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
        code, values = entry["code"], dict(entry.get("values", {}))
        for name in _MILLIONTHS:
            if isinstance(values.get(name), int):
                values[name] = f"{values[name] / 1_000_000:.6g}"
        try:
            sentence = templates[code].format_map(values)
        except KeyError, ValueError, IndexError:
            sentence = code
        out.append(Sentence(code=code, sentence=sentence))
    return out
