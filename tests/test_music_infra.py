import asyncio
import threading
from datetime import UTC, datetime, timedelta

import pytest

from pequeno_principe.domain.music_queue import Track
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.music_cache_files import MusicCacheFileSystem
from pequeno_principe.infra.music_cache_index import SQLiteMusicCacheIndex
from pequeno_principe.infra.music_spotify import parse_spotify_page
from pequeno_principe.services.music_cache import MusicCacheManager


async def test_reconcile_directory_scan_does_not_block_loop(tmp_path):
    started = threading.Event()
    release = threading.Event()

    class SlowFileSystem(MusicCacheFileSystem):
        def list_files(self):
            started.set()
            assert release.wait(5)
            return super().list_files()

    class Index:
        async def all(self):
            return []

    fs = SlowFileSystem(tmp_path)
    cache = MusicCacheManager(Index(), fs, None)
    task = asyncio.create_task(cache.reconcile())
    try:
        assert await asyncio.to_thread(started.wait, 5)
        assert not task.done()
    finally:
        release.set()
        await task


async def test_cache_reconcile_pins_ttl_and_disk(tmp_path):
    class Clock:
        current = datetime(2026, 1, 1, tzinfo=UTC)

        def now(self):
            return self.current

    clock = Clock()
    db = Database(tmp_path / "db")
    await db.open()
    try:
        await db.migrate()
        index = SQLiteMusicCacheIndex(db)
        fs = MusicCacheFileSystem(tmp_path / "cache")
        cache = MusicCacheManager(index, fs, clock, ttl_days=1, min_free_bytes=10**30)
        track = Track("title", "https://youtu.be/abc", 1, "youtube", "abc")
        (fs.directory / "one").write_bytes(b"123")
        (fs.directory / "orphan.part").write_bytes(b"")
        await index.put("youtube:abc", "one", 3, clock.now().timestamp())
        await index.put("missing", "missing", 1, clock.now().timestamp())
        await cache.pin(track)
        clock.current += timedelta(days=2)
        await cache.reconcile()
        assert fs.exists("one")
        assert not (fs.directory / "orphan.part").exists()
        assert len(await index.all()) == 1
        assert not await cache.reserve(1)
        await cache.unpin(track)
        await cache.cleanup()
        assert await index.all() == []
    finally:
        await db.close()


def test_spotify_metadata():
    assert (
        parse_spotify_page(
            '<meta property="og:title" content="Título">'
            '<meta property="og:description" content="Artista · Álbum · Song · 2024">'
        )
        == "Título Artista"
    )


@pytest.mark.asyncio
async def test_autocomplete_debounces_per_user():
    import asyncio

    from pequeno_principe.services.music_autocomplete import MusicAutocomplete

    class Resolver:
        calls = []

        async def search(self, query, limit=10):
            self.calls.append(query)
            return []

    resolver = Resolver()
    autocomplete = MusicAutocomplete(resolver, debounce=0.03)
    first = asyncio.create_task(autocomplete.search("first", user_id=1))
    await asyncio.sleep(0.005)
    await autocomplete.search("second", user_id=1)
    await first
    assert resolver.calls == ["second"]
    assert not autocomplete.users
