"""The Documents and Jobs shapes of contracts/api.d.ts."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

DocumentState = Literal["waiting", "parsing", "ready", "failed"]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


class ReleaseRef(BaseModel):
    release_id: str
    number: int


class GroupRef(BaseModel):
    group_id: UUID
    name: str


class DocumentRow(BaseModel):
    document_id: UUID
    external_id: str
    title: str
    state: DocumentState
    current_version: str | None
    versions: int
    pages: int | None
    words: int | None
    problems: int
    access_groups: list[GroupRef]
    updated_at: datetime
    in_live_release: bool


class VersionRow(BaseModel):
    version: str
    content_sha256: str
    media_type: str
    bytes: int
    effective_from: date
    effective_to: date | None
    created_at: datetime
    state: DocumentState
    error: str | None
    releases: list[ReleaseRef]
    cited_30d: int
    retrieved_30d: int


class DocumentDetail(DocumentRow):
    history: list[VersionRow]


class Uploaded(BaseModel):
    document_id: UUID
    version: str
    job_id: UUID | None
    unchanged: bool


class Span(BaseModel):
    start: int
    end: int


class PageInfo(BaseModel):
    page: int
    start: int
    end: int
    width: int
    height: int
    words: int


class Block(BaseModel):
    kind: Literal["heading", "paragraph", "list_item", "table", "caption", "other"]
    start: int
    end: int
    page: int | None
    box: tuple[int, int, int, int, int] | None


class ChunkView(BaseModel):
    chunk_id: str
    ordinal: int
    spans: list[Span]
    page: int | None
    tokens: int
    context: str


class Problem(BaseModel):
    code: Literal[
        "empty_page",
        "scanned_page",
        "low_agreement",
        "broken_table",
        "text_lost_in_chunks",
        "hidden_text",
        "odd_characters",
        "possible_instructions",
    ]
    page: int | None
    span: Span | None
    detail: str


class Checks(BaseModel):
    other_parser: str
    words_here: int
    words_there: int
    shared_bp: int


class ParsedView(BaseModel):
    document_id: UUID
    title: str
    version: str
    parser: str
    text: str
    pages: list[PageInfo]
    blocks: list[Block]
    chunks: list[ChunkView]
    problems: list[Problem]
    checks: Checks | None


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class AccessChange(Body):
    access_groups: Annotated[list[UUID], Field(min_length=1, max_length=100)]


class DeleteRequest(Body):
    reason: Reason


class Removed(BaseModel):
    files: int
    passages: int
    vectors: int
    stored_embeddings: int
    traces_scrubbed: int
    # Null for a purge made before these were looked for: no number is made up for it.
    test_questions: int | None = None
    test_set_copies: int | None = None


class Deletion(BaseModel):
    deletion_id: UUID
    document_id: UUID
    version: str | None
    reason: str
    requested_at: datetime
    purged_at: datetime | None
    removed: Removed | None


class Progress(BaseModel):
    done: int
    total: int
    stage: str


class Job(BaseModel):
    job_id: UUID
    kind: Literal["document.parse", "index.build", "document.purge", "eval.run"]
    state: Literal["queued", "running", "done", "failed", "cancelled"]
    subject_id: str | None
    progress: Progress | None
    attempts: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None
