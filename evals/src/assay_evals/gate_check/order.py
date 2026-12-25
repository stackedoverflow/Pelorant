"""The recorded shuffle order of units, and the units chosen for human labels."""

import hashlib
from collections.abc import Iterable


def unit_order(seed: int, unit_ids: Iterable[str]) -> list[str]:
    """Units in the order they enter the gate."""

    def key(unit_id: str) -> tuple[str, str]:
        return hashlib.sha256(f"{seed}:{unit_id}".encode()).hexdigest(), unit_id

    return sorted(set(unit_ids), key=key)


def is_labelled(seed: int, unit_id: str, share_bp: int) -> bool:
    """Whether people label this unit. Each unit is chosen on its own, whatever the others are."""
    digest = hashlib.sha256(f"label:{seed}:{unit_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 10000 < share_bp
