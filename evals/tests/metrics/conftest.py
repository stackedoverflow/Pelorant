"""Builders for complete, schema-shaped traces."""

from collections.abc import Callable
from typing import Any

import pytest
from pelorant_evals.metrics.records import Gold, Trace, parse_trace

STAGES = ("auth", "scope", "release", "access_filter", "embed", "dense", "keyword",
          "fusion", "rerank", "pack", "refusal", "generate", "citations")  # fmt: skip


def passage(chunk: str, start: int = 0, end: int = 10, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "chunk_id": chunk, "document_id": "D", "version": "1", "text_ref": "sha",
        "spans": [{"start": start, "end": end}], "tokens": 100,
        "dense_rank": None, "dense_score": None, "keyword_rank": None, "keyword_score": None,
        "matched_words": [], "fused_rank": None, "fused_points": None, "rerank_rank": None,
        "rerank_score": None, "prompt_position": None, "fate": "not_retrieved_far_enough",
    }  # fmt: skip
    return base | kw


def raw_trace(passages: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    keep = kw.pop("keep", 2)
    budget = kw.pop("budget", 1000)
    statuses = kw.pop("statuses", {})
    stages = [
        {
            "name": name, "status": statuses.get(name, "ok"), "start_us": i * 10, "duration_us": 10,
            "budget_ms": None, "in_count": None, "out_count": keep if name == "rerank" else None,
            "dropped": [], "cost_nano": 0,
        }
        for i, name in enumerate(STAGES)
    ]  # fmt: skip
    base: dict[str, Any] = {
        "schema_version": 1, "trace_id": "t1", "org_id": "o", "domain_id": "d", "session_id": "s",
        "user_id": None, "question_id": "q1", "run_id": None, "kind": "eval", "traffic": "simulated",
        "role": "none", "started_at": "2026-01-01T00:00:00Z", "question_ref": "sha", "as_of": "2026-01-01",
        "used": {
            "release_id": "r", "config_id": "c", "index_id": "i", "release_display": "1", "provider": "stub",
            "model": "m", "model_reported": None, "pinned": True, "prompt_id": "p", "reasoning": "none",
            "threshold": 0, "token_budget": budget, "code_version": "v",
        },
        "access": {"groups": ["all-staff"], "access_hash": "h", "tombstone_version": 0, "grant_id": None},
        "deadline_ms": 10000, "total_us": 2_000_000, "upstream_wait_us": 1_900_000, "first_token_us": 500_000, "cost_nano": 0,
        "outcome": "answered", "error_code": None, "degraded": [], "stages": stages, "passages": passages,
        "decisions": [], "prompt": None, "answer": {"text_ref": "sha", "finish": "stop", "tokens": 5, "lead_missing": False},
        "claims": [], "calls": [], "why": [{"code": "answered", "values": {}}], "complete": True, "missing": [],
    }  # fmt: skip
    return base | kw


def make_gold(*spans: tuple[int, int], **kw: Any) -> Gold:
    evidence = [{"document_id": "D", "version": "1", "start": a, "end": b} for a, b in spans]
    base: dict[str, Any] = {"question_id": "q1", "answerable": True, "evidence": tuple(evidence)}
    return Gold.model_validate(base | kw, strict=False)


@pytest.fixture
def make_passage() -> Callable[..., dict[str, Any]]:
    return passage


@pytest.fixture
def make_raw() -> Callable[..., dict[str, Any]]:
    return raw_trace


@pytest.fixture
def make_trace() -> Callable[..., Trace]:
    return lambda passages, **kw: parse_trace(raw_trace(passages, **kw))


@pytest.fixture
def gold() -> Callable[..., Gold]:
    return make_gold
