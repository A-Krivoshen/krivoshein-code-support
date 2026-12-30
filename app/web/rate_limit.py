"""In-memory rate limits for the web assistant. Keys never touch sqlite."""

from __future__ import annotations

import asyncio
import time

# Keep at most a day of hits so hourly and daily windows share one bucket.
_MEMORY_WINDOW_SEC = 24 * 60 * 60


class MemoryRateLimiter:
    def __init__(self) -> None:
        self._events: dict[tuple[str, str], list[float]] = {}
        self._lock = asyncio.Lock()

    def reset(self) -> None:
        self._events.clear()

    def _prune(self, key: str, kind: str, now: float) -> list[float]:
        bucket = self._events.setdefault((kind, key), [])
        cutoff = now - _MEMORY_WINDOW_SEC
        if bucket and bucket[0] < cutoff:
            self._events[(kind, key)] = [ts for ts in bucket if ts >= cutoff]
        return self._events[(kind, key)]

    async def too_many(
        self,
        key: str,
        kind: str,
        *,
        limit: int,
        window_seconds: float,
    ) -> bool:
        if limit <= 0:
            return False
        now = time.monotonic()
        async with self._lock:
            bucket = self._prune(key, kind, now)
            start = now - max(0.01, float(window_seconds))
            count = sum(1 for ts in bucket if ts >= start)
            return count >= limit

    async def hit(self, key: str, kind: str) -> None:
        now = time.monotonic()
        async with self._lock:
            self._prune(key, kind, now).append(now)


_LIMITER = MemoryRateLimiter()


def get_rate_limiter() -> MemoryRateLimiter:
    return _LIMITER
