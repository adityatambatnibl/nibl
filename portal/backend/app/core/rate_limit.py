"""Simple in-memory limits against password guessing and e-mail flooding.

The portal runs as ONE process (run-prod.bat: --workers 1), so memory is enough.
Behind IIS every request comes from 127.0.0.1, so the limit is per e-mail address.
A restart of the service clears all counters.
"""
from __future__ import annotations

import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self, max_hits: int, window_seconds: int, clock=time.monotonic):
        self.max_hits = max_hits
        self.window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str) -> deque:
        q = self._hits.setdefault(key, deque())
        cutoff = self._clock() - self.window
        while q and q[0] <= cutoff:
            q.popleft()
        return q

    def blocked_for(self, key: str) -> int:
        """Seconds until `key` may try again; 0 = allowed now."""
        key = (key or "").strip().lower()
        with self._lock:
            q = self._recent(key)
            if len(q) < self.max_hits:
                if not q:
                    self._hits.pop(key, None)       # keep memory small
                return 0
            return max(1, int(q[0] + self.window - self._clock()) + 1)

    def hit(self, key: str) -> None:
        key = (key or "").strip().lower()
        with self._lock:
            self._recent(key).append(self._clock())

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop((key or "").strip().lower(), None)


# 10 wrong passwords per e-mail in 15 minutes; 3 "forgot password" mails per e-mail per hour.
login_failures = RateLimiter(max_hits=10, window_seconds=15 * 60)
forgot_requests = RateLimiter(max_hits=3, window_seconds=60 * 60)


def minutes(seconds: int) -> int:
    return max(1, (seconds + 59) // 60)
