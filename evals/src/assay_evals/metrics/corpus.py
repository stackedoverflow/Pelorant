"""Parsing and chunking metrics, which describe a document set and not one answer."""

import itertools
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence

from .query import holds
from .records import Chunk, EvidenceSpan
from .result import MetricResult, Part, Reason, measured, not_measured


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def text_coverage(gold_text: str, parsed_text: str) -> MetricResult:
    """Gold words that survive parsing, counted with repeats. Order is scored separately."""
    metric = "parse.text_coverage"
    gold = Counter(_plain(gold_text).split())
    if not gold:
        return not_measured(metric, Reason.NOTHING_TO_MEASURE)
    missing = gold - Counter(_plain(parsed_text).split())
    parts = [Part(word, 0.0, f"missing {count} time(s)") for word, count in sorted(missing.items())]
    return measured(metric, gold.total() - missing.total(), gold.total(), parts)


Cell = tuple[str, int, int]


def table_cells(gold: Mapping[Cell, str], parsed: Mapping[Cell, str]) -> MetricResult:
    """A cell is right when the same table, row and column hold the same text."""
    metric = "parse.table_cells"
    if not gold:
        return not_measured(metric, Reason.NOTHING_TO_MEASURE)
    parts = []
    for cell, text in sorted(gold.items()):
        got = parsed.get(cell)
        right = got is not None and _plain(got) == _plain(text)
        note = "right" if right else ("missing" if got is None else f"read {got!r}, expected {text!r}")
        parts.append(Part(f"{cell[0]} row {cell[1]} column {cell[2]}", float(right), note))
    return measured(metric, sum(p.credit for p in parts), len(gold), parts)


def reading_order(gold_blocks: Sequence[str], parsed_text: str) -> MetricResult:
    """A neighbouring pair is right when the second block still follows the first."""
    metric = "parse.reading_order"
    if len(gold_blocks) < 2:
        return not_measured(metric, Reason.NOTHING_TO_MEASURE)
    text = _plain(parsed_text)
    parts = []
    for i, (first, second) in enumerate(itertools.pairwise(gold_blocks)):
        a, b = _plain(first), _plain(second)
        start = text.find(a)
        right = start >= 0 and text.find(b, start + len(a)) >= 0
        parts.append(
            Part(f"blocks {i} and {i + 1}", float(right), "in order" if right else "lost or swapped")
        )
    return measured(metric, sum(p.credit for p in parts), len(parts), parts)


def evidence_whole(evidence: Sequence[EvidenceSpan], chunks: Sequence[Chunk]) -> MetricResult:
    metric = "chunk.evidence_whole"
    spans = sorted(set(evidence), key=lambda e: e.ref)
    if not spans:
        return not_measured(metric, Reason.NO_RELEVANT)
    parts = []
    for span in spans:
        keeper = next((c.chunk_id for c in chunks if holds(c.document_id, c.version, c.spans, span)), None)
        parts.append(Part(span.ref, float(keeper is not None), keeper or "split across chunks or missing"))
    return measured(metric, sum(p.credit for p in parts), len(spans), parts)


def duplication(chunks: Sequence[Chunk]) -> MetricResult:
    """Share of indexed tokens that repeat text an earlier chunk already holds.

    Chunks record spans in code points and a token total, not token positions, so a partly
    repeated chunk's tokens are split by the share of its code points that repeat.
    """
    metric = "chunk.duplication"
    total = sum(c.tokens for c in chunks)
    if not total:
        return not_measured(metric, Reason.NOTHING_TO_MEASURE)
    seen: dict[tuple[str, str], set[int]] = {}
    parts = []
    for chunk in sorted(chunks, key=lambda c: (c.document_id, c.version, c.chunk_id)):
        points = {i for span in chunk.spans for i in range(span.start, span.end)}
        before = seen.setdefault((chunk.document_id, chunk.version), set())
        repeated = chunk.tokens * len(points & before) / len(points) if points else 0.0
        before |= points
        if repeated:
            parts.append(Part(chunk.chunk_id, repeated, "tokens repeated, apportioned by code points"))
    return measured(metric, sum(p.credit for p in parts), total, parts)
