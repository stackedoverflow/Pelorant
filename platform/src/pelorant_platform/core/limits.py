"""Sign-in rate limiting, held in this process.

A slot is taken before the password is checked and given back on success, so a
burst of parallel guesses can't slip through. Keys come from what was submitted,
never from what exists, so the reply is the same with or without an account.
Each server process counts on its own.
"""

import math
import time
from collections import OrderedDict
from collections.abc import Callable

from .errors import TooManyAttempts

WINDOW_SECONDS = 15 * 60
PER_EMAIL = 10
PER_ADDRESS = 50
MAX_KEYS = 50_000


class SignInLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._failures: OrderedDict[tuple[str, str], list[float]] = OrderedDict()

    def _recent(self, key: tuple[str, str]) -> list[float]:
        start = self._clock() - WINDOW_SECONDS
        return [at for at in self._failures.get(key, []) if at > start]

    def take(self, email: str, address: str | None = None) -> float:
        """Count one attempt or raise. Returns what `give_back` needs."""
        limits = [(("email", email), PER_EMAIL)]
        if address is not None:
            limits.append((("address", address), PER_ADDRESS))
        now = self._clock()
        for key, limit in limits:
            recent = self._recent(key)
            if len(recent) >= limit:
                raise TooManyAttempts(math.ceil(recent[0] + WINDOW_SECONDS - now))
        for key, _ in limits:
            self._failures[key] = [*self._recent(key), now]
            self._failures.move_to_end(key)
        # Bounded, so made-up addresses can't use up memory. The longest untouched go first.
        while len(self._failures) > MAX_KEYS:
            self._failures.popitem(last=False)
        return now

    def give_back(self, taken: float, email: str, address: str | None = None) -> None:
        for key in (("email", email), ("address", address or "")):
            if taken in (attempts := self._failures.get(key, [])):
                attempts.remove(taken)
