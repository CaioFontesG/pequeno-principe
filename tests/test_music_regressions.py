import asyncio
import threading
from pathlib import Path

import pytest
import yt_dlp

from pequeno_principe.domain.music_queue import Track
from pequeno_principe.infra.music_loaders import DownloadTrackLoader
from pequeno_principe.infra.music_spotify import parse_spotify_page
from pequeno_principe.infra.music_ytdlp import YTDLPResolver, ytdlp_options
from pequeno_principe.services.music_cache import track_key
from pequeno_principe.services.music_resolver import MusicResolver


def test_actual_ytdlp_extractor_selection():
    with yt_dlp.YoutubeDL(ytdlp_options()) as ydl:
        assert {"Youtube", "YoutubeSearch", "YoutubeTab", "Soundcloud", "SoundcloudSet"} <= set(
            ydl._ies
        )
        assert "Generic" not in ydl._ies


async def test_flat_metadata_and_partial_playlist():
    # Selected fields captured from ytsearch1:short piano music with extract_flat=True.
    flat = {
        "_type": "url",
        "ie_key": "Youtube",
        "id": "oDkYm4MqgF4",
        "url": "https://www.youtube.com/watch" + "?v=oDkYm4MqgF4",
        "title": '"DAWN" | SOFT PIANO | Luke Faulkner',
        "duration": 343,
        "channel": "Luke Faulkner",
        "uploader": "Luke Faulkner",
        "live_status": None,
        "thumbnails": [
            {"url": "https://i.ytimg.com/vi/oDkYm4MqgF4/hq720.jpg", "height": 202, "width": 360}
        ],
    }

    class FakeYDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def extract_info(self, query, download=False):
            return {"entries": [flat, None, {**flat, "is_live": True}, {**flat, "duration": 9999}]}

    resolver = YTDLPResolver(factory=FakeYDL)
    found = await resolver.search("title")
    playlist = await resolver.resolve("https://www.youtube.com/playlist" + "?list=abc", 42)
    direct = resolver.track_from_entry({**flat, "ie_key": None, "extractor_key": "Youtube"}, 42)
    assert len(playlist) == 1 and playlist.skipped == 3
    assert track_key(found[0]) == track_key(playlist[0]) == track_key(direct)
    assert (found[0].artist, found[0].thumbnail, found[0].duration) == (
        "Luke Faulkner",
        "https://i.ytimg.com/vi/oDkYm4MqgF4/hq720.jpg",
        343,
    )


async def test_sqlite_index_round_trip(tmp_path):
    from pequeno_principe.infra.database import Database
    from pequeno_principe.infra.music_cache_index import SQLiteMusicCacheIndex

    db = Database(tmp_path / "cache.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        index = SQLiteMusicCacheIndex(db)
        await index.put("youtube:abc", "one", 5, 123.0)
        await index.put("youtube:abc", "one", 7, 124.0)
        assert await index.all() == [("youtube:abc", "one", 7, 124.0)]
        await index.remove("youtube:abc")
        assert await index.all() == []
    finally:
        await db.close()


def test_spotify_actual_metadata():
    assert (
        parse_spotify_page(
            '<meta property="og:title" content="Track">'
            '<meta property="og:description" content="Artist · Album · Song · 2024">'
        )
        == "Track Artist"
    )
    assert (
        parse_spotify_page(
            '<meta property="og:title" content="Track">'
            '<meta property="music:musician_description" content="Other">'
            '<meta property="og:description" content="Artist · Album · Song · 2024">'
        )
        == "Track Other"
    )


async def test_composed_spotify_resolver():
    class Spotify:
        async def query(self, url):
            return "title artist"

    class Resolver:
        async def resolve(self, query, requester_id):
            return query, requester_id

    assert await MusicResolver(Resolver(), Spotify()).resolve(
        "https://open.spotify.com/track/abc", 5
    ) == ("title artist", 5)


def test_container_selects_music_loader(tmp_path, monkeypatch):
    from dataclasses import replace

    from pequeno_principe.config import Settings
    from pequeno_principe.container import Container
    from pequeno_principe.infra.music_loaders import StreamTrackLoader

    monkeypatch.setenv("DISCORD_TOKEN", "test")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "db"))
    monkeypatch.setenv("MUSIC_CACHE_DIR", str(tmp_path / "cache"))
    settings = Settings.from_env(load_file=False)
    download = Container(settings)
    stream = Container(replace(settings, music_mode="stream"))
    assert isinstance(download.music_loader, DownloadTrackLoader)
    assert isinstance(stream.music_loader, StreamTrackLoader)
    assert download.music_resolver.spotify is download.spotify


async def test_download_dedup_cancellation_and_cookies(tmp_path):
    started, proceed = threading.Event(), threading.Event()
    original = tmp_path / "cookies.txt"
    original.write_text("original", encoding="utf-8")

    class Cache:
        result = None

        async def lookup(self, track):
            return self.result

        def destination(self, track):
            return tmp_path / "track.audio"

        async def reserve(self, size):
            return True

        async def release(self, size):
            pass

        async def store(self, track, size):
            self.result = self.destination(track)

        async def cleanup(self):
            pass

    class YDL:
        calls = 0

        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def download(self, urls):
            YDL.calls += 1
            assert Path(self.options["cookiefile"]) != original
            Path(self.options["cookiefile"]).write_text("modified", encoding="utf-8")
            started.set()
            proceed.wait(5)
            self.options["progress_hooks"][0]({"downloaded_bytes": 3})
            Path(self.options["outtmpl"].replace("%(ext)s", "webm")).write_bytes(b"abc")

    cache = Cache()
    loader = DownloadTrackLoader(cache, None, max_size=100, cookies=original, factory=YDL)
    track = Track("title", "https://youtu.be/abc", 1, "youtube", "abc")
    first = asyncio.create_task(loader.load(track))
    assert await asyncio.to_thread(started.wait, 5)
    second = asyncio.create_task(loader.load(track))
    await asyncio.sleep(0)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    proceed.set()
    downloaded = Path(await second)
    assert await asyncio.to_thread(downloaded.read_bytes) == b"abc"
    assert YDL.calls == 1
    assert original.read_text(encoding="utf-8") == "original"
    assert await loader.load(track) == str(cache.result)


async def test_last_download_cancellation_cleans_file(tmp_path):
    started = threading.Event()

    class Cache:
        async def lookup(self, track):
            return None

        def destination(self, track):
            return tmp_path / "track.audio"

        async def reserve(self, size):
            return True

        async def release(self, size):
            pass

    class YDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def download(self, urls):
            started.set()
            while True:
                self.options["progress_hooks"][0]({"downloaded_bytes": 0})
                threading.Event().wait(0.01)

    loader = DownloadTrackLoader(Cache(), None, max_size=100, factory=YDL)
    task = asyncio.create_task(loader.load(Track("x", "https://youtu.be/x", 1, "youtube", "x")))
    assert await asyncio.to_thread(started.wait, 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not list(tmp_path.iterdir())
