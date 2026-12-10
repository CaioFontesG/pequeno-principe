import asyncio
from collections import OrderedDict
from collections.abc import Callable, Sequence
from time import monotonic

from pequeno_principe.domain.music_queue import Track
from pequeno_principe.ports.music import TrackResolver


class MusicAutocomplete:
    def __init__(
        self,
        resolver: TrackResolver,
        *,
        capacity: int = 128,
        ttl: float = 300,
        debounce: float = 0.2,
        timeout: float = 2.4,
        clock: Callable[[], float] = monotonic,
    ):
        if capacity < 1 or ttl <= 0 or not 0 < timeout < 3 or debounce < 0:
            raise ValueError("configuração inválida")
        self.resolver = resolver
        self.capacity, self.ttl, self.debounce, self.timeout = capacity, ttl, debounce, timeout
        self.clock = clock
        self.cache: OrderedDict[str, tuple[float, Sequence[Track]]] = OrderedDict()
        self.pending: dict[str, asyncio.Task] = {}
        self.users: dict[int, asyncio.Task] = {}

    async def close(self):
        tasks = set(self.users.values()) | set(self.pending.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _search(self, key: str) -> Sequence[Track]:
        try:
            await asyncio.sleep(self.debounce)
            results = tuple(await self.resolver.search(key))[:25]
            self.cache[key] = (self.clock(), results)
            self.cache.move_to_end(key)
            while len(self.cache) > self.capacity:
                self.cache.popitem(last=False)
            return results
        except Exception:
            return ()
        finally:
            self.pending.pop(key, None)

    async def search(self, query: str, user_id: int | None = None) -> Sequence[Track]:
        if user_id is not None:
            previous = self.users.get(user_id)
            if previous is not None:
                previous.cancel()
            if len(self.users) >= self.capacity and user_id not in self.users:
                return ()
            task = asyncio.create_task(self._user_search(query))
            self.users[user_id] = task
            try:
                return await task
            except asyncio.CancelledError:
                return ()
            finally:
                if self.users.get(user_id) is task:
                    del self.users[user_id]
        return await self._cached_search(query)

    async def _user_search(self, query: str) -> Sequence[Track]:
        await asyncio.sleep(self.debounce)
        return await self._cached_search(query, delayed=False)

    async def _cached_search(self, query: str, *, delayed: bool = True) -> Sequence[Track]:
        key = query.strip().casefold()
        if not key:
            return ()
        cached = self.cache.get(key)
        if cached and self.clock() - cached[0] < self.ttl:
            self.cache.move_to_end(key)
            return cached[1]
        self.cache.pop(key, None)
        task = self.pending.get(key)
        if task is None:
            # A bounded cache must not be accompanied by unbounded in-flight searches.
            if len(self.pending) >= self.capacity:
                return ()
            task = asyncio.create_task(self._search(key) if delayed else self._search_now(key))
            self.pending[key] = task
        try:
            return await asyncio.wait_for(asyncio.shield(task), self.timeout)
        except TimeoutError:
            return ()

    async def _search_now(self, key: str) -> Sequence[Track]:
        # The user-specific debounce already elapsed.
        try:
            results = tuple(await self.resolver.search(key))[:25]
            self.cache[key] = (self.clock(), results)
            self.cache.move_to_end(key)
            while len(self.cache) > self.capacity:
                self.cache.popitem(last=False)
            return results
        except Exception:
            return ()
        finally:
            self.pending.pop(key, None)
