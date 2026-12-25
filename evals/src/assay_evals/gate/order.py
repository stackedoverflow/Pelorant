"""The order units enter the gate: fixed by a seeded hash before the run, never by completion."""

import hashlib
from collections.abc import Iterable


def _by_hash(prefix: str, unit_ids: Iterable[str]) -> list[str]:
    return sorted(unit_ids, key=lambda u: (hashlib.sha256(f"{prefix}{u}".encode()).hexdigest(), u))


def unit_order(seed: int, unit_ids: Iterable[str]) -> list[str]:
    return _by_hash(f"{seed}:", unit_ids)


def label_order(seed: int, unit_ids: Iterable[str]) -> list[str]:
    return _by_hash(f"label:{seed}:", unit_ids)


def labelled_units(seed: int, unit_ids: Iterable[str], share_bp: int) -> frozenset[str]:
    """The units people must label: the first `share` of the label order, rounded up."""
    ordered = label_order(seed, unit_ids)
    count = -(-len(ordered) * share_bp // 10_000)
    return frozenset(ordered[:count])
