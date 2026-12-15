import time
from collections import deque
from enum import StrEnum
from math import ceil


class Priority(StrEnum):
    ACHIEVEMENTS = "achievements"
    PRESENCE = "presence"
    CLIPS = "clips"
    GAMEPASS = "gamepass"


class RequestBudget:
    _shares = {
        Priority.ACHIEVEMENTS: 1.0,
        Priority.PRESENCE: 0.75,
        Priority.CLIPS: 0.5,
        Priority.GAMEPASS: 0.4,
    }
    _reserve = {
        Priority.ACHIEVEMENTS: 2 / 150,
        Priority.PRESENCE: 20 / 150,
        Priority.CLIPS: 40 / 150,
        Priority.GAMEPASS: 60 / 150,
    }

    def __init__(self, limit=120, window=3600, server_limit=150, clock=time.monotonic):
        if limit < 1 or window <= 0 or server_limit < 1:
            raise ValueError("Invalid request budget")
        self.limit, self.window, self.server_limit, self.clock = limit, window, server_limit, clock
        self._requests = deque()
        self._remaining = None
        self._observed_at = 0.0
        self._blocked_until = 0.0

    def try_acquire(self, priority):
        priority = Priority(priority)
        now = self.clock()
        if not self._available(priority, now):
            return False
        if self._remaining is not None:
            self._remaining -= 1
        self._requests.append(now)
        return True

    def remaining(self, priority=Priority.ACHIEVEMENTS) -> int:
        return self._available(Priority(priority), self.clock())

    def _available(self, priority, now):
        while self._requests and self._requests[0] <= now - self.window:
            self._requests.popleft()
        if now >= self._observed_at + self.window:
            self._remaining = None
        if now < self._blocked_until:
            return 0
        available = max(0, ceil(self.limit * self._shares[priority] - len(self._requests)))
        if self._remaining is not None:
            available = min(
                available,
                max(0, ceil(self._remaining - self.server_limit * self._reserve[priority])),
            )
        return available

    def observe(self, headers):
        headers = {str(k).lower(): v for k, v in headers.items()}
        try:
            limit = int(headers.get("x-ratelimit-limit", self.server_limit))
            remaining = headers.get("x-ratelimit-remaining")
            if remaining is None and "x-ratelimit-spent" in headers:
                remaining = limit - int(headers["x-ratelimit-spent"])
            if limit > 0 and remaining is not None:
                self.server_limit = limit
                self._remaining = max(0, min(limit, int(remaining)))
                self._observed_at = self.clock()
        except ValueError, TypeError:
            pass

    def defer(self, seconds):
        self._blocked_until = max(self._blocked_until, self.clock() + max(0, seconds))
