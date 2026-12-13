"""Sliding-window rate limiter, in process memory.

Good for one uvicorn process and as a first line on Lambda. Each Lambda instance
has its own memory, so the cloud also relies on API Gateway throttling and a
DB-backed per-agent cap (Phase 4, see specs/04-plan-review.md G7).
"""

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import HTTPException

DEFAULT_MAX_KEYS = 10_000


@dataclass
class _Bucket:
    window_sec: float
    hits: deque[float] = field(default_factory=deque)

    def expire(self, now: float) -> None:
        cutoff = now - self.window_sec
        while self.hits and self.hits[0] <= cutoff:
            self.hits.popleft()


class RateLimiter:
    def __init__(
        self, clock: Callable[[], float] = time.monotonic, max_keys: int = DEFAULT_MAX_KEYS
    ):
        self._clock = clock
        self._max_keys = max_keys
        self._buckets: dict[str, _Bucket] = {}

    def __len__(self) -> int:
        return len(self._buckets)

    def check(self, key: str, limit: int, window_sec: float = 60) -> None:
        """Record one hit for `key`, or raise 429 if it already has `limit` in the window."""
        if limit < 1 or window_sec <= 0:
            raise ValueError("limit must be >= 1 and window_sec > 0")
        now = self._clock()
        bucket = self._buckets.get(key)
        if bucket is None:
            self._make_room()
            bucket = self._buckets[key] = _Bucket(window_sec)
        bucket.window_sec = window_sec
        bucket.expire(now)

        if len(bucket.hits) >= limit:
            retry = max(1, math.ceil(bucket.hits[0] + window_sec - now))
            raise HTTPException(429, "Too many requests", headers={"Retry-After": str(retry)})
        bucket.hits.append(now)  # only accepted calls count: retries don't extend a block

    def prune(self) -> None:
        """Drop keys with no hits left inside their window."""
        now = self._clock()
        for key in list(self._buckets):
            bucket = self._buckets[key]
            bucket.expire(now)
            if not bucket.hits:
                del self._buckets[key]

    def _make_room(self) -> None:
        if len(self._buckets) < self._max_keys:
            return
        self.prune()
        # still full: evict the oldest keys (dicts keep insertion order)
        while len(self._buckets) >= self._max_keys:
            del self._buckets[next(iter(self._buckets))]


rate_limiter = RateLimiter()
