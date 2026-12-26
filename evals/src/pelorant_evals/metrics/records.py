"""Typed views of the records that metrics read.

The trace models hold only the fields a metric uses. `contracts/trace.schema.json` stays the
full shape, and a test fails if a modelled field drifts from it.
"""

import json
from collections.abc import Mapping
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

StageName = Literal[
    "auth", "scope", "release", "access_filter", "embed", "dense", "keyword",
    "fusion", "rerank", "pack", "refusal", "generate", "citations",
]  # fmt: skip
StageStatus = Literal["ok", "skipped", "timed_out", "failed", "fallback", "cached"]
Fate = Literal[
    "not_retrieved_far_enough", "dropped_by_reranker", "over_budget", "duplicate",
    "access_blocked", "removed", "in_prompt", "cited",
]  # fmt: skip
Outcome = Literal["answered", "refused", "incomplete", "access_removed", "error"]


class _Record(BaseModel):
    """Unread trace fields are ignored; read ones are never coerced."""

    model_config = ConfigDict(strict=True, frozen=True, extra="ignore")


class Span(_Record):
    start: int = Field(ge=0)
    end: int = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> Span:
        if self.end < self.start:
            raise ValueError("a span ends before it starts")
        return self


class Passage(_Record):
    chunk_id: str
    document_id: str
    version: str
    spans: tuple[Span, ...]
    tokens: int = Field(ge=0)
    dense_rank: int | None
    keyword_rank: int | None
    fused_rank: int | None
    rerank_rank: int | None
    rerank_score: int | None
    prompt_position: int | None
    fate: Fate

    @property
    def in_prompt(self) -> bool:
        return self.fate in ("in_prompt", "cited")


class Stage(_Record):
    name: StageName
    status: StageStatus
    start_us: int = Field(ge=0)
    duration_us: int = Field(ge=0)
    out_count: int | None
    cost_nano: int


class Used(_Record):
    release_id: str
    token_budget: int
    threshold: int


class Check(_Record):
    check: Literal["source_exists", "quote_found", "numbers_match", "dates_match", "support_judged"]
    result: Literal["pass", "fail", "not_run"]


class Claim(_Record):
    index: int
    passages: tuple[str, ...]
    checks: tuple[Check, ...]


class Answer(_Record):
    finish: Literal["stop", "length", "refused", "broken"]
    # Null when the call was cut off before the provider counted.
    tokens: int | None
    lead_missing: bool


class Call(_Record):
    """One model call made for this answer."""

    job: Literal["answer", "judge", "embed", "rerank", "draft"]
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    usage_source: Literal["provider", "estimate"]
    cost_nano: int = 0

    @property
    def guessed(self) -> bool:
        """An estimate of nothing changes no total: a local model has no tokens or cost to report."""
        spent = self.cost_nano or self.input_tokens or self.output_tokens
        return self.usage_source == "estimate" and bool(spent)


class Trace(_Record):
    trace_id: str
    question_id: str | None
    session_id: str
    kind: Literal["live", "shadow", "eval", "replay", "experiment"]
    traffic: Literal["real", "replayed", "simulated"]
    role: Literal["live", "candidate", "none"]
    started_at: AwareDatetime
    used: Used
    calls: tuple[Call, ...]
    cost_nano: int
    total_us: int = Field(ge=0)
    upstream_wait_us: int | None = Field(ge=0)
    first_token_us: int | None
    outcome: Outcome
    error_code: str | None
    degraded: tuple[str, ...]
    stages: tuple[Stage, ...]
    passages: tuple[Passage, ...]
    answer: Answer | None
    claims: tuple[Claim, ...]
    complete: bool
    missing: tuple[str, ...]
    cached_from: str | None = None

    @model_validator(mode="after")
    def _unique_passages(self) -> Trace:
        # A passage listed twice would count its evidence twice, so the record is corrupt.
        ids = [p.chunk_id for p in self.passages]
        if len(ids) != len(set(ids)):
            raise ValueError("a chunk appears twice among the passages")
        return self

    def stage(self, name: StageName) -> Stage | None:
        return next((s for s in self.stages if s.name == name), None)


def parse_trace(data: Mapping[str, object]) -> Trace:
    """Validate a decoded trace. JSON mode lets arrays become tuples without loosening types."""
    return Trace.model_validate_json(json.dumps(data))


class EvidenceSpan(_Record):
    """Gold evidence, already located in the normalised text of one document version."""

    document_id: str
    version: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @property
    def ref(self) -> str:
        return f"{self.document_id}@{self.version}[{self.start}:{self.end}]"


class Chunk(_Record):
    chunk_id: str
    document_id: str
    version: str
    spans: tuple[Span, ...]
    tokens: int = Field(ge=0)


class Gold(_Record):
    """What is true about one question, independent of any release."""

    question_id: str
    answerable: bool
    evidence: tuple[EvidenceSpan, ...]
    evidence_mode: Literal["all", "any"] = "all"

    def units(self) -> tuple[tuple[EvidenceSpan, ...], ...]:
        """What must be found, each as its acceptable alternatives.

        `any` evidence is one requirement that several spans can satisfy. An unanswerable or
        no-access question has nothing a release should find, even when it lists evidence.
        """
        if not self.answerable or not self.evidence:
            return ()
        if self.evidence_mode == "any":
            return (self.evidence,)
        return tuple((span,) for span in self.evidence)


def resolve_quote(document_id: str, version: str, text: str, quote: str) -> EvidenceSpan:
    """Locate a gold quote in normalised text, in code points (see positions.md)."""
    start = text.find(quote)
    if start < 0:
        raise ValueError(f"evidence quote not found in {document_id} version {version}")
    return EvidenceSpan(document_id=document_id, version=version, start=start, end=start + len(quote))
