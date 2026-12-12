import asyncio
from dataclasses import replace

import pytest
from test_music_player import Cache, Clock, Listener, Loader, Output, Random, settle

from pequeno_principe.domain.music_queue import LoopMode, Track
from pequeno_principe.domain.radio import eligible, title_key
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.guild_settings import SQLiteGuildSettingsRepository
from pequeno_principe.infra.music_radio import YouTubeMixRecommender
from pequeno_principe.infra.music_ytdlp import YTDLPResolver
from pequeno_principe.services.music_player import MusicPlayerService
from pequeno_principe.services.radio import RadioSession


def track(identifier, title=None, artist="Artista"):
    return Track(
        title or identifier,
        "https://www.youtube.com/watch?v=" + identifier,
        1,
        "youtube",
        identifier,
        200,
        artist,
    )


class Preferences:
    def __init__(self):
        self.enabled = True

    async def get_radio_enabled(self, guild_id):
        return self.enabled

    async def set_radio_enabled(self, guild_id, enabled):
        self.enabled = enabled


class Recommender:
    def __init__(self, tracks):
        self.tracks = tracks
        self.calls = 0
        self.wait = None

    async def recommend(self, seed):
        self.calls += 1
        if self.wait:
            await self.wait.wait()
        return self.tracks


def service(recommender):
    return MusicPlayerService(
        Loader(),
        Cache(),
        Clock(),
        Random(),
        Listener(),
        recommender=recommender,
        radio_preferences=Preferences(),
    )


def test_filters_and_normalization():
    a = track("a", "Beyoncé - Halo (Official Video)", "Beyoncé - Topic")
    b = track("b", "Halo [lyrics]", "Beyoncé")
    assert title_key(a) == title_key(b) == "halo"
    assert eligible(track("c", "Song remix ao vivo"), 1800)
    for title in ("Full album", "10 hours song", "my mix", "24/7 music", "live stream"):
        assert not eligible(track("c", title), 1800)
    assert not eligible(replace(b, duration=None), 1800)
    assert not eligible(replace(b, duration=89), 1800)


@pytest.mark.asyncio
async def test_session_history_artist_avoid_and_exhaustion():
    seed = track("seed", "First")
    duplicate = track("dupe", "First (Official Video)")
    same_artist = track("same", "Other")
    other = track("other", "Different", "Else")
    recommender = Recommender([duplicate, same_artist, other])
    session = RadioSession(recommender, 1800)
    session.started(seed)
    session.started(track("seed2", "Second"))
    assert (await session.choose()).id == "other"
    session.reject(other)
    assert await session.choose() is None
    assert await session.choose() is None
    assert recommender.calls == 2
    assert session.reason == "filtradas"


async def test_radio_without_youtube_seed_reports_reason():
    session = RadioSession(Recommender([]), 1800)
    assert await session.choose() is None
    assert session.reason == "sem referência"


@pytest.mark.asyncio
async def test_priority_loop_and_skip():
    rec = Recommender([track("suggest", "Suggestion", "Else"), track("next", "Next", "Else")])
    player = service(rec)
    output = Output()
    await player.enqueue(1, track("seed", "Seed"), output)
    await settle()
    assert (await player.snapshot(1)).queue[0].id == "suggest"
    assert await player.enqueue(1, track("human", "Human")) == 1
    assert [t.id for t in (await player.snapshot(1)).queue] == ["human", "suggest"]
    await player.set_loop(1, LoopMode.QUEUE)
    assert [t.id for t in (await player.snapshot(1)).queue] == ["human"]
    await player.set_loop(1, LoopMode.OFF)
    await player.skip(1)
    await settle()
    assert (await player.snapshot(1)).queue[0].id == "suggest"
    await player.remove(1, 0)
    await settle()
    assert (await player.snapshot(1)).queue[0].id == "next"
    await player.shutdown()


@pytest.mark.asyncio
async def test_waiting_for_mix_and_stop_cancels():
    rec = Recommender([track("suggest", "Suggestion", "Else")])
    rec.wait = asyncio.Event()
    player, output = service(rec), Output()
    await player.enqueue(1, track("seed"), output)
    await settle()
    output.plays[-1][1]["after"](None)
    await settle()
    snap = await player.snapshot(1)
    assert snap.current is None and snap.radio_state == "procurando"
    rec.wait.set()
    await settle()
    assert (await player.snapshot(1)).current.id == "suggest"
    await player.shutdown()


async def test_empty_radio_disconnects_after_search_exhausted():
    rec = Recommender([])
    rec.wait = asyncio.Event()
    player, output = service(rec), Output()
    player.idle_seconds = 0.02
    await player.enqueue(1, track("seed"), output)
    await settle()
    output.plays[-1][1]["after"](None)
    await settle()
    await asyncio.sleep(0.04)
    assert (await player.snapshot(1)).radio_state == "procurando"
    assert not output.disconnected
    rec.wait.set()
    await settle()
    assert player._players[1].radio.exhausted
    await asyncio.sleep(0.04)
    assert await player.snapshot(1) is None
    assert output.disconnected
    await player.shutdown()


@pytest.mark.asyncio
async def test_listener_and_bitrate_changes():
    rec = Recommender([track("suggest", "Suggestion", "Else")])
    player, output = service(rec), Output()
    output.channel_bitrate = 96000
    output.bitrate = lambda: output.channel_bitrate
    await player.enqueue(1, [track("seed"), track("human")], output)
    await settle()
    assert output.plays[-1][1]["bitrate"] == 96000
    output.channel_bitrate = 64000
    await player.set_listeners(1, 0)
    await player.skip(1)
    await settle()
    assert output.plays[-1][1]["bitrate"] == 64000
    assert rec.calls == 0
    await player.set_listeners(1, 1)
    await settle()
    assert rec.calls == 1
    await player.shutdown()


@pytest.mark.asyncio
async def test_stop_cancels_search():
    rec = Recommender([])
    rec.wait = asyncio.Event()
    player = service(rec)
    await player.enqueue(1, track("seed"), Output())
    await settle()
    task = player._players[1].radio_task
    await player.stop(1)
    await settle()
    assert task.cancelled()
    await player.shutdown()


@pytest.mark.asyncio
async def test_human_request_during_search_starts_immediately():
    rec = Recommender([track("suggest", "Suggestion", "Else")])
    rec.wait = asyncio.Event()
    player, output = service(rec), Output()
    await player.enqueue(1, track("seed"), output)
    await settle()
    output.plays[-1][1]["after"](None)
    await settle()
    await player.enqueue(1, track("human"))
    await settle()
    assert (await player.snapshot(1)).current.id == "human"
    assert output.plays[-1][0] == "human"
    rec.wait.set()
    await settle()
    assert len((await player.snapshot(1)).queue) <= 1
    await player.shutdown()


@pytest.mark.asyncio
async def test_failed_search_retries_only_after_new_human():
    class Failing(Recommender):
        async def recommend(self, seed):
            self.calls += 1
            raise OSError("offline")

    rec = Failing([])
    player = service(rec)
    await player.enqueue(1, track("seed"), Output())
    await settle()
    assert (await player.snapshot(1)).radio_state == "falha"
    await player.set_listeners(1, 1)
    await settle()
    assert rec.calls == 1
    await player.enqueue(1, track("second"))
    await player.skip(1)
    await settle()
    assert rec.calls == 3
    await player.shutdown()


@pytest.mark.asyncio
async def test_loop_repeats_current_suggestion():
    rec = Recommender([track("suggest", "Suggestion", "Else")])
    player, output = service(rec), Output()
    await player.enqueue(1, track("seed"), output)
    await settle()
    await player.skip(1)
    await settle()
    assert (await player.snapshot(1)).current.id == "suggest"
    await player.set_loop(1, LoopMode.TRACK)
    output.plays[-1][1]["after"](None)
    await settle()
    snap = await player.snapshot(1)
    assert snap.current.id == "suggest" and not snap.queue
    await player.skip(1)
    assert (await player.snapshot(1)).current is None
    await player.shutdown()


def test_song_identity_including_unicode_and_artist():
    from pequeno_principe.domain.radio import track_artist

    a = track("a", "Queen - Bohemian Rhapsody (Lyrics)", "Canal qualquer")
    b = track("b", "Bohemian Rhapsody", "QueenVEVO")
    assert (title_key(a), track_artist(a)) == (title_key(b), track_artist(b))
    for title in (
        "Queen | Bohemian Rhapsody official music video",
        "Bohemian Rhapsody – Queen official audio",
    ):
        item = track("c", title, "Queen - Topic")
        assert title_key(item) == "bohemian rhapsody"
    assert title_key(track("d", "宇宙の歌", "歌手")) == "宇宙の歌"


def test_official_channel_and_version_suffix_identity():
    from pequeno_principe.domain.radio import track_artist

    def identity(item):
        return track_artist(item), title_key(item)

    queen = track("a", "Queen - Bohemian Rhapsody (Official Video)", "Queen Official")
    for suffix in (
        "Remastered 2011",
        "Remaster",
        "Live",
        "Version",
        "Versão",
        "Radio Edit",
        "2011",
    ):
        assert identity(track("b", f"Bohemian Rhapsody - {suffix}", "Queen - Topic")) == identity(
            queen
        )
        assert identity(track("b", f"Bohemian Rhapsody - {suffix}", "Queen")) == identity(queen)
    live = track("c", "Evidências - Ao Vivo", "Chitãozinho & Xororó - Topic")
    original = track("d", "Chitãozinho & Xororó - Evidências", "Chitãozinho & Xororó - Topic")
    assert identity(live) == identity(original)
    assert identity(queen) != identity(track("e", "Queen - Don't Stop Me Now", "Queen Official"))


@pytest.mark.asyncio
async def test_listener_departure_notifies_cancelled_search():
    rec = Recommender([])
    rec.wait = asyncio.Event()
    player = service(rec)
    await player.enqueue(1, track("seed"), Output())
    await settle()
    assert (await player.snapshot(1)).radio_state == "procurando"
    player.listener.events.clear()
    await player.set_listeners(1, 0)
    await settle()
    assert ("state_changed", (1,)) in player.listener.events
    assert (await player.snapshot(1)).radio_state != "procurando"
    await player.shutdown()


@pytest.mark.asyncio
async def test_unexpected_radio_error_is_contained():
    player = service(Recommender([track("suggest", "Suggestion", "Else")]))
    original = player.cache.pin

    async def pin(item):
        if item.id == "suggest":
            raise RuntimeError("failed")
        await original(item)

    player.cache.pin = pin
    await player.enqueue(1, track("seed"), Output())
    await settle()
    assert (await player.snapshot(1)).radio_state == "falha"
    await player.shutdown()


async def test_previous_move_shuffle_keep_suggestion_last():
    player = service(Recommender([track("suggest", "Suggestion", "Else")]))
    await player.enqueue(1, track("seed"), Output())
    await settle()
    await player.enqueue(1, [track("human1"), track("human2")])
    await player.move(1, 2, 0)
    await player.shuffle(1)
    assert (await player.snapshot(1)).queue[-1].id == "suggest"
    await player.skip(1)
    await settle()
    await player.previous(1)
    assert (await player.snapshot(1)).queue[-1].id == "suggest"
    await player.shutdown()


@pytest.mark.asyncio
async def test_suggestion_waits_when_listeners_leave():
    rec = Recommender([track("suggest", "Suggestion", "Else")])
    player, output = service(rec), Output()
    await player.enqueue(1, track("seed"), output)
    await settle()
    await player.set_listeners(1, 0)
    output.plays[-1][1]["after"](None)
    await settle()
    assert (await player.snapshot(1)).current is None
    await player.set_listeners(1, 1)
    await settle()
    assert (await player.snapshot(1)).current.id == "suggest"
    await player.shutdown()


@pytest.mark.asyncio
async def test_preference_migration(tmp_path):
    db = Database(tmp_path / "radio.db")
    await db.open()
    await db.migrate()
    await db.migrate()
    repo = SQLiteGuildSettingsRepository(db)
    assert not await repo.get_radio_enabled(1)
    await repo.set_radio_enabled(1, True)
    assert await repo.get_radio_enabled(1)
    assert not await repo.get_radio_enabled(2)
    await db.close()


@pytest.mark.asyncio
async def test_recommender_factory():
    calls = []

    class Factory:
        def __init__(self, options):
            calls.append(options)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def extract_info(self, url, download):
            calls.append(url)
            return {
                "entries": [
                    {
                        "id": "abcdefghijk",
                        "url": "https://youtube.com/watch?v=abcdefghijk&list=RDx",
                        "title": "Song",
                        "duration": 200,
                        "channel": "Artist",
                    }
                ]
            }

    result = await YouTubeMixRecommender(YTDLPResolver(factory=Factory)).recommend(
        track("dQw4w9WgXcQ")
    )
    assert result[0].url == "https://www.youtube.com/watch?v=abcdefghijk"
    assert result[0].requester_id == 0 and result[0].artist == "Artist"
    assert calls[0]["playlistend"] == 25 and calls[0]["extract_flat"] is True
