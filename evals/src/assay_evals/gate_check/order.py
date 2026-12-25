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
    """Units in the order they are chosen for labelling."""
    return _ordered(f"label:{seed}:", unit_ids)


def labelled_units(seed: int, unit_ids: Iterable[str], share_bp: int) -> set[str]:
    """The first ceil(share * units) units of the label order."""
    ordered = label_order(seed, unit_ids)
    return set(ordered[: (len(ordered) * share_bp + 9999) // 10000])
