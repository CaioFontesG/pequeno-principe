import asyncio
import hashlib
import logging
from collections import Counter

from pequeno_principe.ports.core import Clock
from pequeno_principe.ports.music import CacheFileSystem, CacheIndex

log = logging.getLogger(__name__)


def track_key(track):
    if not track.extractor or not track.id:
        raise ValueError("A faixa precisa de extrator e identificador.")
    return f"{track.extractor.casefold()}:{track.id}"


def filename_for(track):
    return hashlib.sha256(track_key(track).encode()).hexdigest() + ".audio"


class MusicCacheManager:
    def __init__(
        self,
        index: CacheIndex,
        filesystem: CacheFileSystem,
        clock: Clock,
        *,
        ttl_days=7,
        max_bytes=2 * 1024**3,
        min_free_bytes=2 * 1024**3,
    ):
        self.index, self.fs, self.clock = index, filesystem, clock
        self.ttl = ttl_days * 86400
        self.max_bytes, self.min_free_bytes = max_bytes, min_free_bytes
        self.pins = Counter()
        self.reserved = 0
        self.lock = asyncio.Lock()

    def now(self):
        return self.clock.now().timestamp()

    async def pin(self, track):
        async with self.lock:
            self.pins[track_key(track)] += 1
            await self._touch(track)

    async def unpin(self, track):
        async with self.lock:
            key = track_key(track)
            if self.pins[key] > 1:
                self.pins[key] -= 1
            else:
                self.pins.pop(key, None)

    async def _touch(self, track):
        for key, name, size, _ in await self.index.all():
            if key == track_key(track):
                await self.index.put(key, name, size, self.now())

    async def touch(self, track):
        async with self.lock:
            await self._touch(track)

    def destination(self, track):
        return self.fs.path(filename_for(track))

    async def lookup(self, track):
        async with self.lock:
            key = track_key(track)
            for row_key, name, size, _ in await self.index.all():
                if row_key == key and self.fs.safe_name(name) and self.fs.exists(name):
                    await self.index.put(key, name, size, self.now())
                    return self.fs.path(name)
            return None

    async def store(self, track, size):
        async with self.lock:
            await self.index.put(track_key(track), filename_for(track), size, self.now())

    async def reconcile(self):
        async with self.lock:
            rows = await self.index.all()
            names = {row[1] for row in rows if self.fs.safe_name(row[1])}
            for name in await asyncio.to_thread(self.fs.list_files):
                if name.endswith(".part") or name not in names:
                    self.fs.unlink(name)
            for key, name, _, _ in rows:
                if not self.fs.safe_name(name) or not self.fs.exists(name):
                    await self.index.remove(key)
        await self.cleanup()

    async def cleanup(self, *, clear=False):
        async with self.lock:
            rows = sorted(await self.index.all(), key=lambda row: row[3])
            total = sum(row[2] for row in rows)
            for key, name, size, used in rows:
                if key not in self.pins and (
                    clear or self.now() - used >= self.ttl or total > self.max_bytes
                ):
                    if self.fs.safe_name(name):
                        self.fs.unlink(name)
                    await self.index.remove(key)
                    total -= size

    async def reserve(self, size):
        async with self.lock:
            if size <= 0 or self.fs.free_bytes() - self.reserved - size < self.min_free_bytes:
                log.warning("Espaço insuficiente no cache; usando stream.")
                return False
            self.reserved += size
            return True

    async def release(self, size):
        async with self.lock:
            self.reserved -= size

    async def stats(self):
        async with self.lock:
            rows = await self.index.all()
            return {
                "bytes": sum(row[2] for row in rows),
                "tracks": len(rows),
                "free_bytes": self.fs.free_bytes(),
            }

    async def clear(self):
        await self.cleanup(clear=True)

    async def run_cleanup(self):
        await self.reconcile()
        while True:
            await asyncio.sleep(3600)
            await self.cleanup()
