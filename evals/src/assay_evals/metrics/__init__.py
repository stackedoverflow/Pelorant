"""Assay's metrics. Names, ranges and directions follow contracts/metrics.json."""

from .aggregate import Aggregate, Score, aggregate, by_group, latency, paired, unclear_share
from .answer_key import AnswerKey, Verdict, VerdictKind, check, parse_key
from .records import Chunk, EvidenceSpan, Gold, Span, Trace, parse_trace, resolve_quote
from .result import METRICS, MetricResult, Part, Reason
from .score import Scorecard, score_answer

__all__ = [
    "METRICS", "Aggregate", "AnswerKey", "Chunk", "EvidenceSpan", "Gold", "MetricResult", "Part",
    "Reason", "Score", "Scorecard", "Span", "Trace", "Verdict", "VerdictKind", "aggregate",
    "by_group", "check", "latency", "paired", "parse_key", "parse_trace", "resolve_quote", "score_answer",
    "unclear_share",
]  # fmt: skip
