import asyncio

import pytest
from test_music_player import Cache, Clock, Listener, Loader, Output, Random, settle, track
from test_radio import Preferences, Recommender
from test_radio import track as radio_track

from pequeno_principe.domain.music_queue import LoopMode
from pequeno_principe.services.music_player import MusicPlayerService


class RecordingCache(Cache):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def pin(self, item):
        self.calls.append(("pin", item.id))
        await super().pin(item)

    async def touch(self, item):
        self.calls.append(("touch", item.id))
        await super().touch(item)

    async def unpin(self, item):
        self.calls.append(("unpin", item.id))
        await super().unpin(item)


def make_player(*, loader=None, cache=None, listener=None, recommender=None):
    return MusicPlayerService(
        loader or Loader(),
        cache or RecordingCache(),
        Clock(),
        Random(),
        listener or Listener(),
        recommender=recommender,
        radio_preferences=Preferences() if recommender else None,
    )


async def test_queue_operations_and_cache_order():
    cache = RecordingCache()
    player = make_player(cache=cache)
    assert await player.enqueue(1, [track("a"), track("b"), track("c"), track("d")], Output()) == 0
    await settle()
    assert cache.calls[:5] == [
        ("pin", "a"),
        ("touch", "a"),
        ("pin", "b"),
        ("touch", "b"),
        ("pin", "c"),
    ]
    assert await player.enqueue(1, track("e")) == 4
    await player.move(1, 3, 0)
    await player.shuffle(1)
    assert [t.id for t in (await player.snapshot(1)).queue] == ["b", "c", "d", "e"]
    assert (await player.remove(1, 1)).id == "c"
    await player.skip(1)
    await settle()
    await player.previous(1)
    await settle()
    assert (await player.snapshot(1)).current.id == "a"
    await player.set_loop(1, LoopMode.QUEUE)
    await player.clear(1)
    assert [call for call in cache.calls if call[0] == "unpin"] == [
        ("unpin", "c"),
        ("unpin", "a"),
        ("unpin", "b"),
        ("unpin", "d"),
        ("unpin", "e"),
    ]
    await player.shutdown()
    assert not any(cache.pins.values())


async def test_pin_failure_rolls_back_in_order():
    class FailingCache(RecordingCache):
        async def pin(self, item):
            if item.id == "b":
                self.calls.append(("pin", item.id))
                raise ValueError("pin")
            await super().pin(item)

    cache = FailingCache()
    player = make_player(cache=cache)
    with pytest.raises(ValueError, match="pin"):
        await player.enqueue(1, [track("a"), track("b")], Output())
    assert cache.calls == [("pin", "a"), ("touch", "a"), ("pin", "b"), ("unpin", "a")]
    assert await player.snapshot(1) is None
    await player.shutdown()


@pytest.mark.parametrize("mode", [LoopMode.TRACK, LoopMode.QUEUE])
async def test_loop_retains_pin_and_touches_each_start(mode):
    cache, output = RecordingCache(), Output()
    player = make_player(cache=cache)
    await player.enqueue(1, track("a"), output)
    await settle()
    await player.set_loop(1, mode)
    output.plays[-1][1]["after"](None)
    await settle()
    assert cache.calls == [("pin", "a"), ("touch", "a"), ("touch", "a"), ("touch", "a")]
    await player.disconnect(1)
    assert cache.calls[-1] == ("unpin", "a")
    await player.shutdown()


async def test_pause_during_load_and_listener_timer_transitions():
    loader, output = Loader(), Output()
    loader.block["a"] = asyncio.Event()
    player = make_player(loader=loader)
    await player.enqueue(1, track("a"), output)
    await player.set_listeners(1, 1)
    await player.pause(1)
    pause_timer = player._players[1].idle
    assert (await player.snapshot(1)).loading and (await player.snapshot(1)).paused
    await player.set_listeners(1, 0)
    alone_timer = player._players[1].idle
    assert alone_timer is not pause_timer
    await player.set_listeners(1, 1)
    assert player._players[1].idle is not alone_timer
    loader.block["a"].set()
    await settle()
    assert (await player.snapshot(1)).paused
    await player.resume(1)
    assert player._players[1].idle is None
    await settle()
    assert pause_timer.cancelled() and alone_timer.cancelled()
    await player.shutdown()


async def test_bitrate_is_rechecked_for_restart_and_falls_back():
    output = Output()
    values = iter([96000, None, 64000])
    calls = []

    def bitrate():
        value = next(values)
        calls.append(value)
        return value

    output.bitrate = bitrate
    player = make_player()
    await player.enqueue(1, [track("a"), track("b")], output, bitrate=128000)
    await settle()
    await player.seek(1, 10)
    await settle()
    await player.skip(1)
    await settle()
    assert calls == [96000, None, 64000]
    assert [args["bitrate"] for _, args in output.plays] == [96000, 128000, 64000]
    await player.shutdown()


async def test_radio_limit_and_discard_unpins_suggestion():
    cache = RecordingCache()
    rec = Recommender([radio_track("suggest", "Suggestion", "Else")])
    player = make_player(cache=cache, recommender=rec)
    await player.enqueue(1, radio_track("seed"), Output())
    await settle()
    assert [t.id for t in (await player.snapshot(1)).queue] == ["suggest"]
    assert await player.enqueue(1, [track(str(i)) for i in range(499)]) == 1
    assert len((await player.snapshot(1)).queue) == 500
    with pytest.raises(ValueError, match="500"):
        await player.enqueue(1, track("extra"))
    await player.set_radio_enabled(1, False)
    assert cache.calls[-1] == ("unpin", "suggest")
    assert not (await player.snapshot(1)).radio_enabled
    await player.shutdown()


async def test_radio_rejects_removed_and_skipped_suggestions():
    rec = Recommender([radio_track("s1", "One", "Else"), radio_track("s2", "Two", "Else")])
    player = make_player(recommender=rec)
    await player.enqueue(1, radio_track("seed"), Output())
    await settle()
    await player.remove(1, 0)
    await settle()
    assert [t.id for t in (await player.snapshot(1)).queue] == ["s2"]
    await player.skip(1)
    await settle()
    await player.skip(1)
    await settle()
    assert list(player._players[1].radio.avoid) == [("youtube", "s1"), ("youtube", "s2")]
    assert (await player.snapshot(1)).radio_state == "filtradas"
    await player.shutdown()


async def test_prefetch_is_replaced_and_errors_are_ignored():
    class PrefetchLoader(Loader):
        def __init__(self):
            super().__init__()
            self.started = []
            self.cancelled = []
            self.gate = asyncio.Event()

        async def load(self, item):
            self.started.append(item.id)
            if item.id == "a":
                return item.id
            if item.id == "d":
                raise ValueError("prefetch")
            try:
                await self.gate.wait()
            except asyncio.CancelledError:
                self.cancelled.append(item.id)
                raise
            return item.id

    loader = PrefetchLoader()
    player = make_player(loader=loader)
    await player.enqueue(1, [track(x) for x in "abcd"], Output())
    await settle()
    assert loader.started == ["a", "b", "c"]
    await player.move(1, 2, 0)
    await settle()
    assert loader.cancelled == ["b", "c"]
    assert loader.started == ["a", "b", "c", "d", "b"]
    assert (await player.snapshot(1)).current.id == "a"
    await player.shutdown()


@pytest.mark.parametrize("kind", ["fila encerrada", "sem ouvintes", "pausa prolongada"])
async def test_idle_event_precedes_disconnect_and_snapshot_is_available(kind):
    class InspectingListener(Listener):
        async def idle_expired(self, guild, reason):
            self.events.append(("idle_expired", (guild, reason)))
            self.snapshot = await player.snapshot(guild)

    listener, output = InspectingListener(), Output()
    player = make_player(listener=listener)
    await player.enqueue(1, track("a"), output)
    await settle()
    if kind == "fila encerrada":
        await player.skip(1)
    elif kind == "sem ouvintes":
        await player.set_listeners(1, 0)
    else:
        await player.set_listeners(1, 1)
        await player.pause(1)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = player.max_pause_seconds = 0
    await player._idle(1, p, kind)
    await settle()
    assert listener.snapshot is None
    assert [name for name, _ in listener.events if name in {"idle_expired", "disconnected"}] == [
        "idle_expired",
        "disconnected",
    ]
    assert ("idle_expired", (1, kind)) in listener.events
    assert output.disconnected
    await player.shutdown()


async def test_idle_without_expired_listener_disconnects_without_exception_log(caplog):
    class DisconnectListener:
        def __init__(self):
            self.events = []

        async def disconnected(self, guild):
            self.events.append(guild)

    output = Output()
    player = make_player()
    await player.enqueue(1, track("a"), output)
    await settle()
    await player.set_listeners(1, 0)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = 0
    listener = DisconnectListener()
    player.listener = listener
    await player._idle(1, p, "sem ouvintes")
    await settle()
    assert output.disconnected
    assert listener.events == [1]
    assert not any(record.exc_info for record in caplog.records)
    await player.shutdown()


class SlowIdleListener(Listener):
    def __init__(self):
        super().__init__()
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def idle_expired(self, guild, reason):
        self.events.append(("idle_expired", (guild, reason)))
        self.started.set()
        await self.release.wait()


async def start_slow_idle():
    listener = SlowIdleListener()
    player = make_player(listener=listener)
    await player.enqueue(1, track("a"), Output())
    await player.set_listeners(1, 0)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = 0
    task = player._spawn(player._idle(1, p, "sem ouvintes"))
    await asyncio.wait_for(listener.started.wait(), 1)
    return player, listener, task


async def test_slow_idle_listener_does_not_block_server_commands():
    player, listener, task = await start_slow_idle()
    await asyncio.wait_for(player.set_listeners(1, 1), 1)
    assert await asyncio.wait_for(player.snapshot(1), 1) is None
    assert not any(name == "disconnected" for name, _ in listener.events)
    listener.release.set()
    await task
    await settle()
    assert [name for name, _ in listener.events if name in {"idle_expired", "disconnected"}] == [
        "idle_expired",
        "disconnected",
    ]
    await player.shutdown()


async def test_enqueue_during_idle_event_preserves_new_player():
    player, listener, task = await start_slow_idle()
    output = Output()
    await asyncio.wait_for(player.enqueue(1, track("b"), output), 1)
    listener.release.set()
    await task
    await settle()
    assert (await player.snapshot(1)).current.id == "b"
    assert not output.disconnected
    await player.shutdown()


async def test_shutdown_during_idle_event_finishes():
    player, listener, task = await start_slow_idle()
    await asyncio.wait_for(player.shutdown(), 1)
    assert task.done()
    assert not listener.release.is_set()


async def test_shutdown_during_idle_removal_does_not_start_new_events():
    class SlowCache(RecordingCache):
        async def unpin(self, item):
            self.started.set()
            await self.release.wait()
            await super().unpin(item)

    cache, listener = SlowCache(), SlowIdleListener()
    cache.started, cache.release = asyncio.Event(), asyncio.Event()
    player = make_player(cache=cache, listener=listener)
    await player.enqueue(1, track("a"), Output())
    await player.set_listeners(1, 0)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = 0
    task = player._spawn(player._idle(1, p, "sem ouvintes"))
    await asyncio.wait_for(cache.started.wait(), 1)
    events_before_shutdown = list(listener.events)
    await asyncio.wait_for(player.shutdown(), 1)
    assert task.done()
    assert listener.events == events_before_shutdown
    assert not player._tasks


async def test_shutdown_during_idle_notice_leaves_no_disconnected_task():
    class BlockingDisconnectListener(SlowIdleListener):
        async def disconnected(self, guild):
            self.disconnect_started.set()
            await self.disconnect_release.wait()

    listener = BlockingDisconnectListener()
    listener.disconnect_started, listener.disconnect_release = asyncio.Event(), asyncio.Event()
    player = make_player(listener=listener)
    await player.enqueue(1, track("a"), Output())
    await player.set_listeners(1, 0)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = 0
    player._spawn(player._idle(1, p, "sem ouvintes"))
    await asyncio.wait_for(listener.started.wait(), 1)
    await asyncio.wait_for(player.shutdown(), 1)
    await asyncio.sleep(0)
    remaining = list(player._tasks)
    for task in remaining:
        task.cancel()
    await asyncio.gather(*remaining, return_exceptions=True)
    assert not remaining
    assert not listener.disconnect_started.is_set()


async def test_idle_notice_captures_channel_before_removal_finishes():
    class ChannelListener(Listener):
        async def idle_expired(self, guild, reason):
            self.notified_channel = self.channel

    class ChangingOutput(Output):
        async def stop(self):
            listener.channel = "new"
            await super().stop()

    listener = ChannelListener()
    listener.channel = "old"
    player = make_player(listener=listener)
    await player.enqueue(1, track("a"), ChangingOutput())
    await player.set_listeners(1, 0)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = 0
    await player._idle(1, p, "sem ouvintes")
    assert listener.channel == "new"
    assert listener.notified_channel == "old"
    await player.shutdown()


async def test_idle_stop_failure_still_emits_events():
    class FailingOutput(Output):
        async def stop(self):
            raise RuntimeError("stop failed")

    listener, output = Listener(), FailingOutput()
    player = make_player(listener=listener)
    await player.enqueue(1, track("a"), output)
    await player.set_listeners(1, 0)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = 0
    with pytest.raises(RuntimeError, match="stop failed"):
        await player._idle(1, p, "sem ouvintes")
    await settle()
    assert output.disconnected
    assert await player.snapshot(1) is None
    assert [name for name, _ in listener.events if name in {"idle_expired", "disconnected"}] == [
        "idle_expired",
        "disconnected",
    ]
    await player.shutdown()


async def test_idle_listener_exception_does_not_prevent_disconnect():
    class FailingListener(Listener):
        async def idle_expired(self, guild, reason):
            raise RuntimeError("listener")

    output = Output()
    player = make_player(listener=FailingListener())
    await player.enqueue(1, track("a"), output)
    await player.set_listeners(1, 0)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = 0
    await player._idle(1, p, "sem ouvintes")
    assert output.disconnected and await player.snapshot(1) is None
    await player.shutdown()


async def test_idle_listener_cancellation_does_not_prevent_disconnect():
    class CancelledListener(Listener):
        async def idle_expired(self, guild, reason):
            raise asyncio.CancelledError

    listener, output = CancelledListener(), Output()
    player = make_player(listener=listener)
    await player.enqueue(1, track("a"), output)
    await player.set_listeners(1, 0)
    p = player._players[1]
    p.idle.cancel()
    player.idle_seconds = 0
    await player._idle(1, p, "sem ouvintes")
    await settle()
    assert output.disconnected and await player.snapshot(1) is None
    assert ("disconnected", (1,)) in listener.events
    await player.shutdown()


async def test_radio_search_suppresses_finished_and_obsolete_result():
    class StubbornRecommender(Recommender):
        async def recommend(self, seed):
            self.calls += 1
            try:
                await self.wait.wait()
            except asyncio.CancelledError:
                await self.wait.wait()
            return self.tracks

    rec = StubbornRecommender([radio_track("suggest", "Suggestion", "Else")])
    rec.wait = asyncio.Event()
    listener, output = Listener(), Output()
    player = make_player(listener=listener, recommender=rec)
    await player.enqueue(1, radio_track("seed"), output)
    await settle()
    output.plays[-1][1]["after"](None)
    await settle()
    assert (await player.snapshot(1)).radio_state == "procurando"
    assert not any(name == "queue_finished" for name, _ in listener.events)
    await player.enqueue(1, track("human"))
    await player.set_radio_enabled(1, False)
    rec.wait.set()
    await settle()
    snap = await player.snapshot(1)
    assert snap.current.id == "human" and not snap.queue
    assert player.cache.pins["suggest"] == 0
    await player.skip(1)
    await settle()
    assert [args for name, args in listener.events if name == "queue_finished"] == [(1,)]
    await player.shutdown()


async def test_radio_states_and_schedule_gates():
    rec = Recommender([])
    loader = Loader()
    loader.block["seed"] = asyncio.Event()
    player = make_player(loader=loader, recommender=rec)
    await player.enqueue(1, radio_track("seed"), Output())
    assert (await player.snapshot(1)).radio_state == "sem referência"
    await player.set_loop(1, LoopMode.TRACK)
    loader.block["seed"].set()
    await settle()
    assert rec.calls == 0 and (await player.snapshot(1)).radio_state == "inativo"
    await player.set_listeners(1, 0)
    await player.set_loop(1, LoopMode.OFF)
    await settle()
    assert rec.calls == 0
    await player.set_listeners(1, 1)
    await settle()
    assert rec.calls == 1 and (await player.snapshot(1)).radio_state == "filtradas"
    await player.set_radio_enabled(1, False)
    assert (await player.snapshot(1)).radio_state == "inativo"
    await player.set_radio_enabled(1, True)
    await settle()
    assert rec.calls == 2 and (await player.snapshot(1)).radio_state == "filtradas"
    await player.shutdown()


async def test_activity_cancels_idle_timers():
    player = make_player()
    await player.enqueue(1, track("a"), Output())
    await player.set_listeners(1, 0)
    alone = player._players[1].idle
    await player.set_listeners(1, 1)
    await player.pause(1)
    paused = player._players[1].idle
    await player.resume(1)
    await player.skip(1)
    empty = player._players[1].idle
    await player.enqueue(1, track("b"))
    await settle()
    assert alone.cancelled() and paused.cancelled() and empty.cancelled()
    assert (await player.snapshot(1)).current.id == "b"
    await player.shutdown()
