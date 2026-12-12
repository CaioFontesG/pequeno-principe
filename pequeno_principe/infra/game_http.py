import asyncio
import time
from collections import deque

import aiohttp


def retry_after(headers, default, *, errors=(ValueError, TypeError)):
    try:
        return max(0.0, float(headers.get("Retry-After", default)))
    except errors:
        return default


class SlidingWindowLimiter:
    def __init__(self, clock=time.monotonic, sleep=asyncio.sleep, *, windows=((20, 1), (100, 120))):
        self.clock, self.sleep, self.windows = clock, sleep, tuple(windows)
        self.requests = deque()
        self.lock = asyncio.Lock()
        self.blocked_until = 0.0

    def defer(self, delay):
        self.blocked_until = max(self.blocked_until, self.clock() + delay)

    async def acquire(self):
        async with self.lock:
            while True:
                now = self.clock()
                while self.requests and self.requests[0] <= now - max(w for _, w in self.windows):
                    self.requests.popleft()
                delay = max(0.0, self.blocked_until - now)
                for count, window in self.windows:
                    if len(self.requests) >= count:
                        delay = max(delay, self.requests[-count] + window - now)
                if delay <= 0:
                    self.requests.append(now)
                    return
                await self.sleep(delay)


class GameHttpClient:
    async def fetch(self, session, url, headers):
        async with session.get(
            url, headers=headers, timeout=aiohttp.ClientTimeout(total=10)
        ) as response:
            data = await response.json(content_type=None) if response.status == 200 else None
            return response.status, response.headers, data
