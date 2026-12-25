"""The betting interval of contracts/gate.md, computed by a second route.

The contract writes each factor as ``1 + f * (D - m) / (1 + m)``. With ``x = 1 + m`` the same factor is
``((1 - f) * x + f * (1 + D)) / x``, so this module adds the logs of the numerators once per distinct
difference and subtracts ``n * log(x)``. No ``Y`` and no ``log1p``, so a slip in the main version's
algebra is unlikely to be repeated here. ``exact=True`` recomputes everything in 40-digit decimals.
"""

import math
from collections import Counter
from collections.abc import Sequence
from decimal import Context, Decimal, localcontext

BET_COUNT = 32
BETS: tuple[float, ...] = tuple(
    math.exp(math.log(0.004) + (math.log(0.95) - math.log(0.004)) * i / (BET_COUNT - 1))
    for i in range(BET_COUNT)
)
_DIGITS = 40
# Far below the 1e-9 the two implementations must agree to.
_EXACT_GAP = Decimal("1e-15")


def _counted(differences: Sequence[float]) -> list[tuple[float, int]]:
    for d in differences:
        if not -1.0 <= d <= 1.0:  # also rejects NaN
            raise ValueError(f"A difference must lie between -1 and 1, got {d!r}.")
    return sorted(Counter(differences).items())


def _log_capital(counted: list[tuple[float, int]], m: float) -> float:
    x = 1.0 + m
    n = sum(count for _, count in counted)
    logs = [math.fsum(count * math.log((1.0 - f) * x + f * (1.0 + d)) for d, count in counted) for f in BETS]
    top = max(logs)
    # Factor out the largest term: the capital itself overflows on long runs.
    return top + math.log(math.fsum(math.exp(v - top) for v in logs) / BET_COUNT) - n * math.log(x)


def log_capital(differences: Sequence[float], m: float) -> float:
    """Natural log of capital(m), for m above -1."""
    if not m > -1.0:
        raise ValueError(f"m must be above -1, got {m!r}.")
    return _log_capital(_counted(differences), m)


def _lower(counted: list[tuple[float, int]], threshold: float) -> float:
    target = math.log(threshold)
    low, high = -1.0, 1.0  # capital(1) is at most 1, and -1 is never evaluated
    while True:
        middle = (low + high) / 2.0
        if middle in (low, high):
            return low
        if _log_capital(counted, middle) >= target:
            low = middle
        else:
            high = middle


def _exact_lower(counted: list[tuple[float, int]], threshold: float) -> float:
    with localcontext(Context(prec=_DIGITS)):
        first, last = Decimal("0.004").ln(), Decimal("0.95").ln()
        bets = [(first + (last - first) * i / (BET_COUNT - 1)).exp() for i in range(BET_COUNT)]
        values = [(Decimal(d), count) for d, count in counted]
        n = sum(count for _, count in counted)
        wanted = Decimal(threshold) * BET_COUNT
        low, high = Decimal(-1), Decimal(1)
        while high - low > _EXACT_GAP:
            middle = (low + high) / 2
            x = 1 + middle
            total = Decimal(0)
            for f in bets:
                product = Decimal(1)
                for d, count in values:
                    product *= ((1 - f) * x + f * (1 + d)) ** count
                total += product
            if total >= wanted * x**n:
                low = middle
            else:
                high = middle
        return float(low)


def interval(
    differences: Sequence[float], threshold: float = 40, *, exact: bool = False
) -> tuple[float, float]:
    """Return ``(lower, upper)`` for the mean of differences in [-1, 1].

    ``threshold`` is the capital that rules a value out: 40 for the 95% interval, 20 * K for an alarm.
    ``exact`` is the slow reference mode, meant for checking the normal one.
    """
    if not threshold > 1:
        raise ValueError(f"The threshold must be above 1, got {threshold!r}.")
    solve = _exact_lower if exact else _lower
    counted = _counted(differences)
    negated = sorted((-d, count) for d, count in counted)
    # An empty product is 1, so no data rules nothing out. Adding 0.0 turns -0.0 into 0.0.
    return solve(counted, threshold) + 0.0, -solve(negated, threshold) + 0.0
