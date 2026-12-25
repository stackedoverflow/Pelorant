"""Ranking maths on plain IDs, checked against `ir_measures`.

Ties are broken before these functions see a ranking: they take an ordered list.
"""

import math
from collections.abc import Iterable, Mapping, Sequence


def order_by_score(scored: Iterable[tuple[str, float]]) -> list[str]:
    """Highest score first, then ID ascending as text (contracts/retrieval.md)."""
    pairs = list(scored)
    if any(math.isnan(score) for _, score in pairs):
        raise ValueError("a ranking score is not a number")
    return [item for item, _ in sorted(pairs, key=lambda p: (-p[1], p[0]))]


def _first_seen(ranking: Sequence[str]) -> list[str | None]:
    """A repeat keeps its position but earns nothing, so duplicates can't inflate a score."""
    seen: set[str] = set()
    out: list[str | None] = []
    for item in ranking:
        out.append(None if item in seen else item)
        seen.add(item)
    return out


def recall_at_k(ranking: Sequence[str], grades: Mapping[str, int], k: int) -> float | None:
    """None when nothing is relevant: 0 or 1 would both be made up."""
    relevant = {item for item, grade in grades.items() if grade > 0}
    if not relevant:
        return None
    return len(relevant.intersection(ranking[:k])) / len(relevant)


def reciprocal_rank(ranking: Sequence[str], grades: Mapping[str, int]) -> float | None:
    if not any(grade > 0 for grade in grades.values()):
        return None
    return next((1 / i for i, item in enumerate(ranking, 1) if grades.get(item, 0) > 0), 0.0)


def dcg(gains_by_rank: Iterable[tuple[int, int]]) -> float:
    """Linear gain over log2(rank + 1), as trec_eval computes it."""
    return math.fsum(gain / math.log2(rank + 1) for rank, gain in gains_by_rank)


def ndcg_at_k(ranking: Sequence[str], grades: Mapping[str, int], k: int) -> float | None:
    ideal = sorted((g for g in grades.values() if g > 0), reverse=True)[:k]
    if not ideal:
        return None
    got = dcg(
        (i, max(grades.get(item, 0), 0))
        for i, item in enumerate(_first_seen(ranking[:k]), 1)
        if item is not None
    )
    return got / dcg(enumerate(ideal, 1))
