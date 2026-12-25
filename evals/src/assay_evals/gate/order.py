"""Seeded hashes that fix, before the run, the order of units and which of them people label."""

import hashlib
from collections.abc import Iterable


def unit_order(seed: int, unit_ids: Iterable[str]) -> list[str]:
    return sorted(unit_ids, key=lambda u: (hashlib.sha256(f"{seed}:{u}".encode()).hexdigest(), u))


def label_bucket(seed: int, unit_id: str) -> int:
    """From 0 to 9999. A unit is labelled when its bucket is below `label_share_bp`.

    Each unit is chosen on its own: a fixed count would make later choices depend on earlier ones.
    """
    digest = hashlib.sha256(f"label:{seed}:{unit_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 10_000
