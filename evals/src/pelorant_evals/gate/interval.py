"""The betting confidence sequence for differences bounded in [-1, 1] (contracts/gate.md, "Interval").

Everything works with sums of logs, because capital itself overflows on long runs.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Floats = NDArray[np.float64]

BET_COUNT = 32
BET_LOW = 0.004
BET_HIGH = 0.95
REJECT_AT = 40.0
"""Capital that rules a value out for the 95% interval: 2.5% error on each side."""
ALARM_FACTOR = 20.0
"""Alarms reject at 20 * K, so that K of them share 5%."""

BETS: Floats = np.array(
    [
        math.exp(math.log(BET_LOW) + (math.log(BET_HIGH) - math.log(BET_LOW)) * i / (BET_COUNT - 1))
        for i in range(BET_COUNT)
    ]
)
BETS.setflags(write=False)

# The contract defines capital for m above -1, so the search starts at the first float above it.
_FLOOR = math.nextafter(-1.0, 1.0)


@dataclass(frozen=True, slots=True)
class Sample:
    """Differences grouped by value. The bounds depend only on how often each value occurred."""

    values: Floats
    counts: Floats

    @classmethod
    def of(cls, differences: Sequence[float]) -> Sample:
        array = np.asarray(differences, dtype=np.float64)
        if array.size and not bool(np.all((array >= -1.0) & (array <= 1.0))):
            raise ValueError("Every difference must be a number from -1 to 1.")
        values, counts = np.unique(array, return_counts=True)
        return cls(values, counts.astype(np.float64))

    def negated(self) -> Sample:
        return Sample(-self.values[::-1], self.counts[::-1])


def log_mean_exp(logs: Floats) -> float:
    top = float(logs.max())
    return top + math.log(float(np.exp(logs - top).mean()))


def log_capital(sample: Sample, m: float) -> float:
    """Natural log of the capital bet against "the mean is at most m"."""
    if not m > -1.0:
        raise ValueError("Capital is only defined for m above -1.")
    outcome = (sample.values - m) / (1.0 + m)
    logs = (np.log1p(np.outer(BETS, outcome)) * sample.counts).sum(axis=1)
    return log_mean_exp(logs)


def lower_bound(sample: Sample, reject_at: float = REJECT_AT) -> float:
    """The largest m whose capital reaches `reject_at`, or -1 if there is none."""
    target = math.log(reject_at)
    if not sample.values.size or log_capital(sample, _FLOOR) < target:
        return -1.0
    # Capital falls as m rises, so bisect until no float lies between the two ends.
    low, high = _FLOOR, 1.0
    while (mid := (low + high) / 2.0) not in (low, high):
        if log_capital(sample, mid) >= target:
            low = mid
        else:
            high = mid
    return low


def upper_bound(sample: Sample, reject_at: float = REJECT_AT) -> float:
    return -lower_bound(sample.negated(), reject_at)


@dataclass(frozen=True, slots=True)
class Bounds:
    """One look at one quantity: this look alone, and the best seen over all looks so far."""

    lower_now: float = -1.0
    upper_now: float = 1.0
    lower: float = -1.0
    upper: float = 1.0
    alarm_upper: float = 1.0

    @property
    def inconsistent(self) -> bool:
        return self.lower > self.upper

    def after(self, sample: Sample, alarm_at: float | None = None) -> Bounds:
        """Take another look. `alarm_at` is 20 * K for quantities that can raise an alarm."""
        lower_now = lower_bound(sample)
        upper_now = upper_bound(sample)
        alarm = self.alarm_upper
        if alarm_at is not None:
            alarm = min(alarm, upper_bound(sample, alarm_at))
        return Bounds(lower_now, upper_now, max(self.lower, lower_now), min(self.upper, upper_now), alarm)
