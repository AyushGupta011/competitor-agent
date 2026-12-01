from __future__ import annotations

import asyncio
import time
from collections.abc import Callable


class TokenBucket:
    """Thread/async-safe per-provider token bucket rate limiter."""

    def __init__(
        self,
        rpm: float,
        burst: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._rate_per_sec = rpm / 60.0
        self._capacity = float(burst)
        self._tokens = float(burst)
        self._clock = clock
        self._last_refill = clock()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = self._clock()
        elapsed = max(0.0, now - self._last_refill)
        self._tokens = min(self._capacity, self._tokens + elapsed * self._rate_per_sec)
        self._last_refill = now

    async def acquire(self, wait_timeout: float = 0.5) -> bool:
        deadline = self._clock() + max(0.0, wait_timeout)
        while True:
            async with self._lock:
                self._refill()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return True
                needed = (1.0 - self._tokens) / self._rate_per_sec
            remaining = deadline - self._clock()
            if remaining <= 0 or needed > remaining:
                return False
            await asyncio.sleep(min(needed, remaining, 0.1))


class RateLimiterRegistry:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._buckets: dict[str, TokenBucket] = {}
        self._clock = clock

    def register(self, provider: str, rpm: float, burst: int) -> None:
        self._buckets[provider] = TokenBucket(rpm=rpm, burst=burst, clock=self._clock)

    async def acquire(self, provider: str, wait_timeout: float = 0.5) -> bool:
        bucket = self._buckets.get(provider)
        if bucket is None:
            return True
        return await bucket.acquire(wait_timeout=wait_timeout)
