"""Retrieval, reranking and context metrics for one answer, from its trace.

The thing being found is an evidence requirement, not a chunk, so a score means the same
across releases that chunk differently.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from .ranking import dcg
from .records import EvidenceSpan, Gold, Passage, Span, Trace
from .result import MetricResult, Part, Reason, measured, not_measured

Units = tuple[tuple[EvidenceSpan, ...], ...]
RECALL_K = 10
NDCG_K = 10


def _merged(spans: Sequence[Span]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for start, end in sorted((s.start, s.end) for s in spans):
        # Spans of one chunk are joined by one newline (positions.md), so a gap of 1 is continuous.
        if out and start <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def holds(document_id: str, version: str, spans: Sequence[Span], evidence: EvidenceSpan) -> bool:
    """Whether one chunk keeps the evidence whole."""
    return (document_id, version) == (evidence.document_id, evidence.version) and any(
        start <= evidence.start and evidence.end <= end for start, end in _merged(spans)
    )


def _covered(passage: Passage, units: Units) -> set[int]:
    return {
        i
        for i, alternatives in enumerate(units)
        if any(holds(passage.document_id, passage.version, passage.spans, e) for e in alternatives)
    }


def _unit_ref(alternatives: tuple[EvidenceSpan, ...]) -> str:
    return " or ".join(e.ref for e in alternatives)


def first_ranks(ranking: Sequence[Passage], units: Units) -> list[tuple[int, str] | None]:
    """For each requirement, the position and chunk that first meet it."""
    found: list[tuple[int, str] | None] = [None] * len(units)
    for position, passage in enumerate(ranking, 1):
        for i in _covered(passage, units):
            found[i] = found[i] or (position, passage.chunk_id)
    return found


def _ordered(passages: Sequence[Passage], ranks: dict[str, int | None]) -> list[Passage]:
    ranked = [(rank, p.chunk_id, p) for p in passages if (rank := ranks[p.chunk_id]) is not None]
    return [p for _, _, p in sorted(ranked, key=lambda r: (r[0], r[1]))]


def dense_order(trace: Trace) -> list[Passage]:
    return _ordered(trace.passages, {p.chunk_id: p.dense_rank for p in trace.passages})


def keyword_order(trace: Trace) -> list[Passage]:
    return _ordered(trace.passages, {p.chunk_id: p.keyword_rank for p in trace.passages})


def fused_order(trace: Trace) -> list[Passage]:
    return _ordered(trace.passages, {p.chunk_id: p.fused_rank for p in trace.passages})


def reranker_ran(trace: Trace) -> bool:
    stage = trace.stage("rerank")
    return stage is not None and stage.status == "ok" and "rerank" not in trace.degraded


def reranked_order(trace: Trace) -> list[Passage]:
    """Reranked passages first, then the rest in fused order. Fused order if it didn't run."""
    if not reranker_ran(trace):
        return fused_order(trace)
    head = _ordered(trace.passages, {p.chunk_id: p.rerank_rank for p in trace.passages})
    return head + [p for p in fused_order(trace) if p.rerank_rank is None]


def prompt_order(trace: Trace) -> list[Passage]:
    packed = [p for p in trace.passages if p.in_prompt]
    return sorted(packed, key=lambda p: (p.prompt_position is None, p.prompt_position, p.chunk_id))


def _rank_parts(units: Units, found: list[tuple[int, str] | None], k: int | None) -> list[Part]:
    parts = []
    for alternatives, hit in zip(units, found, strict=True):
        if hit is None:
            parts.append(Part(_unit_ref(alternatives), 0.0, "no passage held it whole"))
        else:
            inside = k is None or hit[0] <= k
            parts.append(Part(_unit_ref(alternatives), float(inside), f"rank {hit[0]}, chunk {hit[1]}"))
    return parts


def _unscorable(metric: str, trace: Trace, units: Units, k: int | None = None) -> MetricResult | None:
    if not units:
        return not_measured(metric, Reason.NO_RELEVANT, k=k)
    if trace.cached_from is not None:
        return not_measured(metric, Reason.CACHED, f"see trace {trace.cached_from}", k=k)
    return None


def recall(trace: Trace, gold: Gold, ranking: Sequence[Passage], k: int = RECALL_K) -> MetricResult:
    metric, units = "retrieval.recall_at_k", gold.units()
    if stop := _unscorable(metric, trace, units, k):
        return stop
    parts = _rank_parts(units, first_ranks(ranking, units), k)
    return measured(metric, sum(p.credit for p in parts), len(units), parts, k=k)


def ndcg_value(ranking: Sequence[Passage], units: Units) -> float:
    """Each requirement earns gain once, at its best rank.

    The ideal puts one requirement per rank and depends only on the question, so releases stay
    comparable. A chunk holding two requirements can beat that ideal, hence the cap at 1.
    """
    got = dcg((hit[0], 1) for hit in first_ranks(ranking, units) if hit and hit[0] <= NDCG_K)
    return min(1.0, got / dcg((i, 1) for i in range(1, min(len(units), NDCG_K) + 1)))


def ndcg(trace: Trace, gold: Gold, ranking: Sequence[Passage]) -> MetricResult:
    metric, units = "retrieval.ndcg_at_10", gold.units()
    if stop := _unscorable(metric, trace, units, NDCG_K):
        return stop
    parts = _rank_parts(units, first_ranks(ranking, units), NDCG_K)
    return measured(metric, ndcg_value(ranking, units), 1, parts, k=NDCG_K)


def mrr(trace: Trace, gold: Gold, ranking: Sequence[Passage]) -> MetricResult:
    metric, units = "retrieval.mrr", gold.units()
    if stop := _unscorable(metric, trace, units):
        return stop
    found = first_ranks(ranking, units)
    best = min((hit[0] for hit in found if hit), default=None)
    return measured(metric, 0.0 if best is None else 1 / best, 1, _rank_parts(units, found, None))


def pack(ranking: Sequence[Passage], token_budget: int) -> list[Passage]:
    """The packing rule of contracts/retrieval.md, used to ask what another order would have sent."""
    packed: list[Passage] = []
    tokens = 0
    for passage in ranking:
        inside_another = any(
            (other.document_id, other.version) == (passage.document_id, passage.version)
            and all(
                any(a <= span.start and span.end <= b for a, b in _merged(other.spans))
                for span in passage.spans
            )
            for other in packed
        )
        if tokens + passage.tokens <= token_budget and not inside_another:
            packed.append(passage)
            tokens += passage.tokens
    return packed


@dataclass(frozen=True, slots=True)
class RerankEffect:
    """Which passages reaching the prompt changed because of the reranker."""

    moved_in: tuple[str, ...]
    moved_out: tuple[str, ...]
    without_reranker: tuple[str, ...]
    replay_matches: bool


def rerank_effect(trace: Trace) -> RerankEffect | None:
    """Pack the fused order under the same limits and compare with what was really sent.

    `replay_matches` says whether the same rule rebuilds the real prompt from the reranked
    order. When it doesn't, the comparison is suspect and the screen should say so.
    """
    stage = trace.stage("rerank")
    if not reranker_ran(trace) or stage is None or stage.out_count is None:
        return None
    keep, budget = stage.out_count, trace.used.token_budget
    unavailable = ("access_blocked", "removed")
    fused = [p for p in fused_order(trace) if p.fate not in unavailable]
    reranked = [p for p in reranked_order(trace) if p.fate not in unavailable]
    actual = {p.chunk_id for p in prompt_order(trace)}
    counterfactual = [p.chunk_id for p in pack(fused[:keep], budget)]
    return RerankEffect(
        moved_in=tuple(sorted(actual - set(counterfactual))),
        moved_out=tuple(sorted(set(counterfactual) - actual)),
        without_reranker=tuple(counterfactual),
        replay_matches={p.chunk_id for p in pack(reranked[:keep], budget)} == actual,
    )


def rerank_metrics(trace: Trace, gold: Gold) -> list[MetricResult]:
    names = ("rerank.ndcg_change", "rerank.promoted", "rerank.demoted")
    units = gold.units()
    if stop := _unscorable(names[0], trace, units):
        return [not_measured(n, stop.reason or Reason.NO_RELEVANT, stop.note) for n in names]
    if not reranker_ran(trace):
        return [not_measured(n, Reason.RERANKER_DID_NOT_RUN) for n in names]
    before, after = fused_order(trace), reranked_order(trace)
    low, high = ndcg_value(before, units), ndcg_value(after, units)
    moves = [
        Part(
            _unit_ref(u),
            0.0,
            f"fused rank {a[0] if a else 'none'}, reranked rank {b[0] if b else 'none'}",
        )
        for u, a, b in zip(units, first_ranks(before, units), first_ranks(after, units), strict=True)
    ]
    change = MetricResult(
        names[0], high - low, None, high - low, 1, tuple(moves), f"{low} before, {high} after"
    )
    effect = rerank_effect(trace)
    if effect is None:
        return [change, *(not_measured(n, Reason.KEEP_UNKNOWN) for n in names[1:])]
    by_id = {p.chunk_id: p for p in trace.passages}
    with_it = set().union(*(_covered(p, units) for p in prompt_order(trace)), set())
    without = set().union(*(_covered(by_id[c], units) for c in effect.without_reranker), set())
    note = "" if effect.replay_matches else "packing replay differs from the recorded prompt"
    results = [change]
    for name, gained, chunks in (
        (names[1], with_it - without, effect.moved_in),
        (names[2], without - with_it, effect.moved_out),
    ):
        parts = [
            Part(
                _unit_ref(u),
                float(i in gained),
                ", ".join(c for c in chunks if i in _covered(by_id[c], units)) or "unchanged",
            )
            for i, u in enumerate(units)
        ]
        results.append(measured(name, len(gained), len(units), parts, note))
    return results


def context_metrics(trace: Trace, gold: Gold) -> list[MetricResult]:
    names = ("context.evidence_recall", "context.wasted_tokens")
    units = gold.units()
    if stop := _unscorable(names[0], trace, units):
        return [not_measured(n, stop.reason or Reason.NO_RELEVANT, stop.note) for n in names]
    packed = prompt_order(trace)
    parts = _rank_parts(units, first_ranks(packed, units), None)
    found = measured(names[0], sum(p.credit for p in parts), len(units), parts)
    total = sum(p.tokens for p in packed)
    if not total:
        return [found, not_measured(names[1], Reason.NO_PASSAGES)]
    spans = tuple((e,) for e in gold.evidence)
    useful = {p.chunk_id: bool(_covered(p, spans)) for p in packed}
    wasted = [
        Part(
            p.chunk_id,
            0.0 if useful[p.chunk_id] else p.tokens,
            "holds evidence" if useful[p.chunk_id] else "no evidence",
        )
        for p in packed
    ]
    return [found, measured(names[1], sum(p.credit for p in wasted), total, wasted)]


@dataclass(frozen=True, slots=True)
class Journey:
    """Where one evidence requirement got to, stage by stage."""

    evidence: str
    dense_rank: int | None
    keyword_rank: int | None
    fused_rank: int | None
    reranked_rank: int | None
    prompt_position: int | None
    lost_at: str | None


def journeys(trace: Trace, gold: Gold) -> list[Journey]:
    units = gold.units()
    orders = (
        dense_order(trace),
        keyword_order(trace),
        fused_order(trace),
        reranked_order(trace),
        prompt_order(trace),
    )
    columns = [first_ranks(order, units) for order in orders]
    cited = {c for claim in trace.claims for c in claim.passages}
    out = []
    for i, alternatives in enumerate(units):
        dense, keyword, fused, reranked, position = (hit[0] if (hit := c[i]) else None for c in columns)
        holders = [p for p in trace.passages if i in _covered(p, units)]
        lost: str | None = None
        if not holders:
            lost = "retrieval"
        elif position is None:
            fates = {p.fate for p in holders}
            if "access_blocked" in fates or "removed" in fates:
                lost = "access"
            elif fates & {"over_budget", "duplicate"}:
                lost = "packing"
            elif "dropped_by_reranker" in fates:
                lost = "reranking"
            else:
                lost = "retrieval"
        elif not any(p.chunk_id in cited for p in holders):
            lost = "citation" if trace.outcome == "answered" else "answer"
        out.append(Journey(_unit_ref(alternatives), dense, keyword, fused, reranked, position, lost))
    return out
