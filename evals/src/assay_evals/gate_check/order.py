"""The recorded shuffle order of units, and the units chosen for human labels."""

import hashlib
from collections.abc import Iterable


def _ordered(prefix: str, unit_ids: Iterable[str]) -> list[str]:
    def key(unit_id: str) -> tuple[str, str]:
        return hashlib.sha256(f"{prefix}{unit_id}".encode()).hexdigest(), unit_id

    return sorted(set(unit_ids), key=key)


def unit_order(seed: int, unit_ids: Iterable[str]) -> list[str]:
    """Units in the order they enter the gate."""
    return _ordered(f"{seed}:", unit_ids)


def label_order(seed: int, unit_ids: Iterable[str]) -> list[str]:
    """The label order of golden/order.json. No gate rule reads it: units are chosen one by one."""
    return _ordered(f"label:{seed}:", unit_ids)


def is_labelled(seed: int, unit_id: str, share_bp: int) -> bool:
    """Whether people label this unit. Each unit is chosen on its own, whatever the others are."""
    digest = hashlib.sha256(f"label:{seed}:{unit_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 10000 < share_bp
