"""The response shapes of contracts/api.d.ts. tests/test_reads_shapes.py fails if the two differ.

Fields have no defaults, so the OpenAPI file says they are always present.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

Outcome = Literal["answered", "refused", "incomplete", "access_removed", "error"]
NeedCode = Literal[
    "no_documents", "documents_failed", "documents_processing", "no_release", "index_building",
    "index_failed", "release_ready_to_promote", "content_newer_than_release", "threshold_not_tuned",
    "not_gated", "failures_rising", "incomplete_traces", "access_alerts",
]  # fmt: skip


class Session(BaseModel):
    access_token: str
    gateway_token: str | None
    expires_at: datetime


class ReleaseRef(BaseModel):
    release_id: str
    number: int


class WeekCounts(BaseModel):
    questions: int
    answered: int
    refused: int
    incomplete: int
    failed: int
    incomplete_traces: int


class Need(BaseModel):
    code: NeedCode
    count: int | None
    subject: str | None


class DomainOverview(BaseModel):
    domain_id: UUID
    slug: str
    name: str
    live: ReleaseRef | None
    documents: int
    documents_with_problems: int
    last_7_days: WeekCounts
    needs: list[Need]


class AnswerRow(BaseModel):
    trace_id: UUID
    started_at: datetime
    question: str | None
    lead: str | None
    outcome: Outcome
    kind: str
    role: Literal["live", "candidate", "none"]
    release: ReleaseRef | None
    asked_by: str | None
    degraded: bool
    complete: bool
    total_us: int
    first_token_us: int | None
    cost_nano: int
    slowest_stage: str | None
    sources: int
    claims: int
    claims_failed: int
    best_score: int | None
    cached: bool
    text_purged: bool


class AnswerPage(BaseModel):
    items: list[AnswerRow]
    next_cursor: str | None
    searched: int | None
    total: int


class Sentence(BaseModel):
    code: str
    sentence: str


class TracedRelease(ReleaseRef):
    live_now: bool


class PassageText(BaseModel):
    text: str | None
    title: str | None
    context: str


class StageTime(BaseModel):
    stage: str
    start_us: int
    duration_us: int
    charged_us: int
    waiting_us: int | None
    cost_nano: int


LostAt = Literal[
    "retrieval", "access", "reranking", "packing", "refusal", "generation", "failed", "cache"
]  # records.schema.json


class Marking(BaseModel):
    question_id: str
    expected: str
    should_refuse: bool
    verdict: Literal["right", "wrong", "unclear"]
    lost_at: str | None


class Typical(BaseModel):
    p50: float
    p95: float


class Usual(BaseModel):
    answers: int
    total_us: Typical
    cost_nano: Typical
    best_score: Typical | None
    stages: dict[str, Typical]


class Experiment(BaseModel):
    trace_id: UUID
    changed: str
    outcome: Outcome


class TraceView(BaseModel):
    record: dict[str, Any]
    question: str | None
    answer: str | None
    prompt: str | None
    why: list[Sentence]
    release: TracedRelease | None
    asked_by: str | None
    passages: dict[str, PassageText]
    time: list[StageTime]
    unexplained_us: int
    question_marking: Marking | None
    usual: Usual | None
    experiments: list[Experiment]
    parent: UUID | None


class Journey(BaseModel):
    dense: int | None
    keyword: int | None
    fused: int | None
    reranked: int | None
    prompt: int | None
    fate: str


class ChangedDocument(BaseModel):
    document_id: UUID
    title: str
    version: str


class Change(BaseModel):
    path: str
    before: str | None
    after: str | None
    # Left out entirely when the change isn't to a document.
    document: ChangedDocument = None  # type: ignore[assignment]


class FirstDifference(BaseModel):
    stage: str
    sentence: str


class StagePair(BaseModel):
    stage: str
    a: str
    b: str
    same: bool
    a_us: int | None
    b_us: int | None


class PassagePair(BaseModel):
    chunk_id: str
    title: str | None
    a: Journey | None
    b: Journey | None


class Kept(BaseModel):
    a: int | None
    b: int | None


class TraceComparison(BaseModel):
    a: AnswerRow
    b: AnswerRow
    same_question: bool
    first_difference: FirstDifference | None
    stages: list[StagePair]
    passages: list[PassagePair]
    settings: list[Change]
    keep: Kept


class Measured(BaseModel):
    stage: str | None
    values: dict[str, float | None]
    samples: int
    missing: int
    reason: str | None
    estimated: int
    trace_ids: list[UUID]
    behind: int


class Point(BaseModel):
    start: datetime
    rows: list[Measured]


class LiveRelease(ReleaseRef):
    live_from: datetime


class Bar(BaseModel):
    lower: float
    upper: float | None
    count: int
    trace_ids: list[UUID]


class Histogram(BaseModel):
    bars: list[Bar]


class Analytics(BaseModel):
    metric: str
    unit: str
    better: Literal["higher", "lower"] | None
    from_: datetime = Field(serialization_alias="from")
    to: datetime
    total: list[Measured]
    points: list[Point]
    releases: list[LiveRelease]
    histogram: Histogram | None
    read: int
    matched: int


class Group(BaseModel):
    label: str
    change: float


class Reason(BaseModel):
    """`gate_reason` of records.schema.json. What a decision didn't record stays left out."""

    code: str
    met: bool
    value: int | float | str | None = None
    line: int | float | None = None
    group: str = None  # type: ignore[assignment]


class RunRow(BaseModel):
    run_id: UUID
    kind: str
    state: Literal["queued", "running", "complete", "incomplete", "failed"]
    live: ReleaseRef | None
    candidate: ReleaseRef | None
    decision: Literal["promote", "roll_back", "hold", "inconclusive"] | None
    stage: Literal["comparison", "canary"] | None
    test_set: str
    units: int
    max_units: int | None
    change: float | None
    lower: float | None
    upper: float | None
    worst_group: Group | None
    reasons: list[Reason]
    started_at: datetime
    finished_at: datetime | None
    cost_nano: int
    data: Literal["measured", "fixture"]


class Connection(BaseModel):
    job: str
    provider: str
    model: str
    hosted: bool
    pinned: bool


class Models(BaseModel):
    connections: list[Connection]
    local_models_only: bool
