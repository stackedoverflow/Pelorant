"""One result shape for every metric, so every number can be opened to its cause."""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class Reason(StrEnum):
    """Why a metric has no value. The screen shows "Not measured" with this cause."""

    NO_RELEVANT = "no_relevant_evidence"
    NO_PASSAGES = "nothing_in_prompt"
    NO_CLAIMS = "no_claims"
    NO_CITATIONS = "no_citations"
    NOT_APPLICABLE = "not_applicable_to_this_question"
    REFUSED = "refused"
    CACHED = "served_from_cache"
    RERANKER_DID_NOT_RUN = "reranker_did_not_run"
    KEEP_UNKNOWN = "reranker_keep_not_recorded"
    JUDGE_NOT_RUN = "judge_not_run"
    NOTHING_TO_MEASURE = "nothing_to_measure"


@dataclass(frozen=True, slots=True)
class MetricSpec:
    stage: str
    higher_is_better: bool
    scored_by: str
    low: float = 0.0
    high: float = 1.0


def _spec(stage: str, better: str = "higher", scored_by: str = "code", low: float = 0.0) -> MetricSpec:
    return MetricSpec(stage, better == "higher", scored_by, low)


# Mirrors contracts/metrics.json; a test compares the two.
METRICS: dict[str, MetricSpec] = {
    "parse.text_coverage": _spec("parsing"),
    "parse.table_cells": _spec("parsing"),
    "parse.reading_order": _spec("parsing"),
    "chunk.evidence_whole": _spec("chunking"),
    "chunk.duplication": _spec("chunking", "lower"),
    "retrieval.recall_at_k": _spec("retrieval"),
    "retrieval.ndcg_at_10": _spec("retrieval"),
    "retrieval.mrr": _spec("retrieval"),
    "rerank.ndcg_change": _spec("reranking", low=-1.0),
    "rerank.promoted": _spec("reranking"),
    "rerank.demoted": _spec("reranking", "lower"),
    "context.evidence_recall": _spec("context"),
    "context.wasted_tokens": _spec("context", "lower"),
    "answer.correct": _spec("answer"),
    "answer.complete": _spec("answer", scored_by="judge"),
    "answer.supported": _spec("answer", scored_by="judge"),
    "citation.precision": _spec("citations", scored_by="judge"),
    "citation.recall": _spec("citations"),
    "citation.right_source": _spec("citations"),
    "refusal.wrong_refusal": _spec("refusal", "lower"),
    "refusal.wrong_answer": _spec("refusal", "lower"),
    "speed.over_budget": _spec("speed", "lower"),
    "trace.complete": _spec("trace"),
}


@dataclass(frozen=True, slots=True)
class Part:
    """One thing that was counted: an evidence span, claim, citation, passage or cell."""

    ref: str
    credit: float
    note: str


@dataclass(frozen=True, slots=True)
class MetricResult:
    metric: str
    value: float | None
    reason: Reason | None
    numerator: float | None
    denominator: float | None
    parts: tuple[Part, ...] = ()
    note: str = ""
    k: int | None = None

    def __post_init__(self) -> None:
        spec = METRICS[self.metric]
        if (self.value is None) == (self.reason is None):
            raise ValueError(f"{self.metric}: give either a value or a reason for having none")
        if self.value is not None and not (math.isfinite(self.value) and spec.low <= self.value <= spec.high):
            raise ValueError(f"{self.metric}: {self.value} is outside [{spec.low}, {spec.high}]")


def measured(
    metric: str,
    numerator: float,
    denominator: float,
    parts: Iterable[Part] = (),
    note: str = "",
    k: int | None = None,
) -> MetricResult:
    """A ratio. Callers handle a zero denominator first, with a reason that says why."""
    return MetricResult(metric, numerator / denominator, None, numerator, denominator, tuple(parts), note, k)


def not_measured(metric: str, reason: Reason, note: str = "", k: int | None = None) -> MetricResult:
    return MetricResult(metric, None, reason, None, None, (), note, k)
