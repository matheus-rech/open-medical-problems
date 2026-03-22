"""Reusable token-bucket rate limiter for scoring data source clients.

Same pattern as ncbi_rate_limiter.py but parameterized per source.
"""
from __future__ import annotations

import asyncio
import time


class TokenBucket:
    """Async-safe token-bucket rate limiter."""

    def __init__(self, rate: float, burst: int | None = None):
        self._rate = rate
        self._burst = burst or max(1, int(rate))
        self._tokens = float(self._burst)
        self._last = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last
            self._tokens = min(self._burst, self._tokens + elapsed * self._rate)
            self._last = now

            if self._tokens < 1.0:
                wait = (1.0 - self._tokens) / self._rate
                await asyncio.sleep(wait)
                self._tokens = 0.0
                self._last = time.monotonic()
            else:
                self._tokens -= 1.0


# Global limiters per data source (lazy-initialized)
_limiters: dict[str, TokenBucket] = {}

_DEFAULT_RATES: dict[str, float] = {
    "who_gho": 5.0,
    "clinicaltrials": 5.0,
    "openalex": 10.0,
    "semantic_scholar": 1.0,
    "nih_reporter": 5.0,
}


def get_limiter(source: str) -> TokenBucket:
    """Return (lazily create) a rate limiter for the given data source."""
    if source not in _limiters:
        rate = _DEFAULT_RATES.get(source, 3.0)
        _limiters[source] = TokenBucket(rate=rate)
    return _limiters[source]
