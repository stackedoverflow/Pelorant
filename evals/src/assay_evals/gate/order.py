"""Seeded hashes that fix, before the run, the order of units and which of them people label."""

import hashlib
from collections.abc import Iterable


def unit_order(seed: int, unit_ids: Iterable[str]) -> list[str]:
    return sorted(unit_ids, key=lambda u: (hashlib.sha256(f"{seed}:{u}".encode()).hexdigest(), u))


def chosen_for_label(seed: int, unit_id: str, share_bp: int) -> bool:
    """Each unit is chosen on its own: a fixed count would make later choices depend on earlier ones."""
    digest = hashlib.sha256(f"label:{seed}:{unit_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 10_000 < share_bp
