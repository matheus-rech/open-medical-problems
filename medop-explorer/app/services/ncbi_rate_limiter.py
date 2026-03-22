"""Token-bucket rate limiter for NCBI E-utilities.

NCBI allows 10 req/s with an API key, 3 req/s without.  This module
provides an async-safe token bucket that refills at the appropriate rate.
"""
from __future__ import annotations

import asyncio
import os
import time


class _TokenBucket:
    """Simple token-bucket rate limiter using an asyncio.Lock."""

    def __init__(self, rate: float, burst: int | None = None):
        self._rate = rate  # tokens per second
        self._burst = burst or int(rate)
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


_global_limiter: _TokenBucket | None = None


def get_ncbi_limiter() -> _TokenBucket:
    """Return (and lazily create) the global NCBI rate limiter."""
    global _global_limiter
    if _global_limiter is None:
        has_key = bool(os.getenv("NCBI_API_KEY", "").strip())
        rate = 10.0 if has_key else 3.0
        _global_limiter = _TokenBucket(rate=rate, burst=int(rate))
    return _global_limiter
