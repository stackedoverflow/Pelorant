"""The Releases shapes of contracts/api.d.ts."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from pelorant_platform.ingest.schemas import Body, DocumentState, Reason, ReleaseRef

ReleaseState = Literal["building", "ready", "failed", "live", "retired"]
Gated = Literal["passed", "first_release", "without_gate"]
Warning = Literal[
    "threshold_not_tuned", "sends_text_to_hosted_model", "model_version_not_pinned", "no_reranker"
]
Origin = Literal["platform", "organisation", "domain", "built_in"]


class ReleaseRow(ReleaseRef):
    note: str
    state: ReleaseState
    created_at: datetime
    created_by: str | None
    documents: int
    passages: int | None
    live_since: datetime | None
    live_until: datetime | None
    gated: Gated | None
    job_id: UUID | None


class Prompt(BaseModel):
    prompt_id: str
    body: str


class Provider(BaseModel):
    job: Literal["answer", "embed", "rerank"]
    provider: str
    model: str
    hosted: bool


class Release(ReleaseRow):
    config_id: str
    index_id: str
    manifest: dict[str, Any]
    prompt: Prompt
    warnings: list[Warning]
    providers: list[Provider]


class DocumentChange(BaseModel):
    document_id: UUID
    title: str
    version: str


class Change(BaseModel):
    path: str
    before: str | None
    after: str | None
    document: DocumentChange | None = None


class NotReady(BaseModel):
    document_id: UUID
    title: str
    state: DocumentState


class SettingRow(BaseModel):
    path: str
    value: str | int
    origin: Origin
    low: int | None = None
    high: int | None = None
    choices: list[str] | None = None


class ToEmbed(BaseModel):
    passages: int
    tokens: int
    highest_cost_nano: int | None


class Draft(BaseModel):
    live: ReleaseRef | None
    changes: list[Change]
    documents: int
    not_ready: list[NotReady]
    settings: list[SettingRow]
    to_embed: ToEmbed


class NewRelease(Body):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
    changes: Annotated[dict[str, str | int], Field(max_length=50)] | None = None


class Promote(Body):
    decision_id: UUID | None = None
    reason: Reason | None = None


class RollBack(Body):
    release_id: str
    reason: Reason


class TrafficEntry(BaseModel):
    change_id: UUID
    at: datetime
    actor: str | None
    change: str
    from_: ReleaseRef | None = Field(serialization_alias="from", validation_alias="from")
    to: ReleaseRef | None
    gated: Gated | None
    reason: str | None


class Traffic(BaseModel):
    live: ReleaseRow | None
    candidate: ReleaseRow | None
    share_bp: int
    history: list[TrafficEntry]
