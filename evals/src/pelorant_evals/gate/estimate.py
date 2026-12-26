"""`units_needed`: how many more units would meet the primary line, if nothing changed."""

import math
from collections.abc import Sequence

import numpy as np

from pelorant_evals.gate.interval import BETS, REJECT_AT, Sample, log_mean_exp

_MOST = 1_000_000
"""An estimate past this many further units is left out."""


def units_needed(differences: Sequence[float], line: float, units: int) -> int | None:
    """Both `differences` and `line` are on the scale fed to the interval.

    Take each bet's average log growth per unit at the line, find the smallest total N where
    capital reaches 40, and return N minus the units that have entered, at least 1.
    """
    # At a line of -1 nothing can be bet against, so there is no estimate to give.
    if not differences or line <= -1.0 or math.fsum(differences) / len(differences) <= line:
        return None
    sample = Sample.of(differences)
    outcome = (sample.values - line) / (1.0 + line)
    growth = (np.log1p(np.outer(BETS, outcome)) * sample.counts).sum(axis=1) / len(differences)

    def reaches(total: int) -> bool:
        return log_mean_exp(growth * total) >= math.log(REJECT_AT)

    if not reaches(units + _MOST):
        return None
    # The projected capital is convex in N and starts at 1, so it crosses 40 only once.
    low, high = 0, units + _MOST
    while high - low > 1:
        mid = (low + high) // 2
        low, high = (low, mid) if reaches(mid) else (mid, high)
    return max(high - units, 1)
