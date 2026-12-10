import asyncio

import pytest

from pequeno_principe.domain.music_links import LinkKind, classify
from pequeno_principe.domain.music_queue import Progress, Track
from pequeno_principe.services.music_autocomplete import MusicAutocomplete


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        ("alguma música", LinkKind.SEARCH),
        ("https://music.youtube.com/watch" + "?v=abc", LinkKind.TRACK),
        ("https://www.youtube.com/playlist" + "?list=abc", LinkKind.PLAYLIST),
        ("https://soundcloud.com/a/sets/b", LinkKind.PLAYLIST),
        ("https://open.spotify.com/track/abc", LinkKind.SPOTIFY_TRACK),
        ("https://open.spotify.com/album/abc", LinkKind.SPOTIFY_UNSUPPORTED),
        ("https://youtube.com.evil.test/watch" + "?v=x", LinkKind.FORBIDDEN),
        ("http://127.0.0.1/", LinkKind.FORBIDDEN),
        ("https://youtube.com@127.0.0.1/", LinkKind.FORBIDDEN),
        ("file:///etc/passwd", LinkKind.FORBIDDEN),
    ],
)
def test_classify(value, kind):
    assert classify(value) == kind


def test_progress_pause_and_seek():
    progress = Progress(duration=100)
    progress.resume(10)
    assert progress.at(20) == 10
    progress.pause(20)
    assert progress.at(50) == 10
    progress.seek(40, 50)
    progress.resume(60)
    assert progress.at(70) == 50
    with pytest.raises(ValueError):
        progress.seek(101, 70)


async def test_autocomplete_timeout_populates_bounded_cache():
    class Resolver:
        calls = 0

        async def search(self, query, limit=10):
            self.calls += 1
            await asyncio.sleep(0.04)
            return [Track(query, query, 0)]

    resolver = Resolver()
    autocomplete = MusicAutocomplete(resolver, capacity=1, debounce=0, timeout=0.01)
    assert await autocomplete.search("abc") == ()
    await asyncio.sleep(0.05)
    assert (await autocomplete.search("ABC"))[0].title == "abc"
    assert resolver.calls == 1
