"""Test questions as they come in (`contracts/fixtures.md`), and the settings a run locks."""

import hashlib
import json
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any, Literal

import rfc8785
from pydantic import BaseModel, ConfigDict, Field, field_validator

from assay_evals.metrics import parse_key


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: str
    version: str | int
    quote: str = Field(min_length=1)


class Line(BaseModel):
    """One line of a questions file. Unknown fields are refused, so a typo is not lost quietly."""

    model_config = ConfigDict(extra="forbid")
    question_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=4000)
    type: str = Field(min_length=1, max_length=60)
    difficulty: str = "medium"
    asker_groups: list[str] = Field(min_length=1)
    as_of: date | None = None
    key: dict[str, Any]
    evidence: list[Evidence] = []
    evidence_mode: Literal["all", "any"] = "all"
    cluster_id: str | None = None
    near_miss: dict[str, Any] | None = None
    origin: str = "generated"
    # Only a signed-in person accepts a question, so whatever a file says is dropped.
    accepted_by: str | None = None

    @field_validator("key")
    @classmethod
    def key_is_markable(cls, value: dict[str, Any]) -> dict[str, Any]:
        parse_key(value)
        return value


def parse_line(text: str) -> Line:
    return Line.model_validate_json(text)


def set_version(bodies: Iterable[Mapping[str, object]]) -> tuple[str, bytes]:
    """The version of a test set and the bytes it is the SHA-256 of (`canonical-json.md`)."""
    ordered = sorted(bodies, key=lambda b: str(b["question_id"]))
    normal = json.loads(unicodedata.normalize("NFC", json.dumps(ordered, ensure_ascii=False)))
    data = rfc8785.dumps(normal)
    return hashlib.sha256(data).hexdigest(), data


# Neither api.d.ts nor the config keys give the owner a way to set these yet, so every run
# locks these and shows them in its report.
_CRITICAL = ("unanswerable", "access_restricted")
_HARD_CHECKS = ("isolation", "deleted_content", "invented_sources")


def default_config(types: Sequence[str], units: int, seed: int, max_units: int | None) -> dict[str, Any]:
    """A `gate_config`. Critical groups are the ones that the test set actually holds."""
    return {
        "schema_version": 1,
        "mode": "improve",
        "primary_metric": "answer.correct",
        "margin_bp": 500,
        "critical_groups": [{"group": g, "margin_bp": 500} for g in _CRITICAL if g in types],
        "max_units": min(max_units or units, units),
        "min_units": 100,
        "look_every": 100,
        "seed": seed,
        "latency_budget_ms": 10_000,
        "latency_margin_bp": 500,
        "cost_budget_nano_per_answer": 0,
        "label_share_bp": 0,
        "hard_checks": list(_HARD_CHECKS),
    }
