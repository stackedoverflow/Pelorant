"""`units_needed`: how many more units would settle the primary metric, if nothing changed."""

import math
from collections.abc import Sequence

import numpy as np

from assay_evals.gate.interval import BETS, REJECT_AT, Sample, log_mean_exp

_TOO_MANY = 10**9


def units_needed(differences: Sequence[float], line: float) -> int | None:
    """Assume each further unit looks like the ones seen, and find where capital reaches 40.

    None when the mean is on the wrong side of the line, when no bet would grow, or when the
    condition has already had enough units.
    """
    if not differences:
        return None
    sample = Sample.of(differences)
    mean = math.fsum(differences) / len(differences)
    if mean <= line:
        return None
    outcome = (sample.values - line) / (1.0 + line)
    growth = (np.log1p(np.outer(BETS, outcome)) * sample.counts).sum(axis=1) / len(differences)

    def reaches(n: int) -> bool:
        return log_mean_exp(growth * n) >= math.log(REJECT_AT)

    if float(growth.max()) <= 0.0 or not reaches(_TOO_MANY):
        return None
    # The projected capital is convex in n and starts at 1, so it crosses 40 only once.
    low, high = 0, _TOO_MANY
    while high - low > 1:
        mid = (low + high) // 2
        low, high = (low, mid) if reaches(mid) else (mid, high)
    return high - len(differences) if high > len(differences) else None
