import asyncio
from collections import Counter
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.domain.music_errors import YouTubeAuthRequired
from pequeno_principe.domain.music_queue import LoopMode, Track
from pequeno_principe.services.music_player import MusicPlayerService


class Clock:
    def __init__(self):
        self.value = datetime(2026, 1, 1, tzinfo=UTC)

    def now(self):
        return self.value


class Cache:
    def __init__(self):
        self.pins = Counter()
        self.touches = []

    async def pin(self, track):
        self.pins[track.id] += 1

    async def unpin(self, track):
        self.pins[track.id] -= 1

    async def touch(self, track):
        self.touches.append(track.id)


class Loader:
    def __init__(self):
        self.block = {}
        self.failed = set()

    async def load(self, track):
        if track.id in self.block:
            await self.block[track.id].wait()
        if track.id in self.failed:
            raise ValueError("falhou")
        return track.id


class Output:
    def __init__(self):
        self.plays = []
        self.disconnected = False

    async def play(self, source, **kwargs):
        self.plays.append((source, kwargs))

    async def stop(self):
        pass

    async def pause(self):
        pass

    async def resume(self):
        pass

    async def disconnect(self):
        self.disconnected = True


class Listener:
    def __init__(self):
        self.events = []

    def __getattr__(self, name):
        async def event(*args):
            self.events.append((name, args))

        return event


class Random:
    def choice(self, values):
        return values[0]


def track(id):
    return Track(id, id, 1, extractor="test", id=id, duration=100)


async def settle():
    for _ in range(10):
        await asyncio.sleep(0)


async def test_queue_limit_is_atomic(setup):
    service, _, cache, _, _, output = setup
    tracks = [track(str(i)) for i in range(500)]
    await service.enqueue(1, tracks, output)
    with pytest.raises(ValueError, match="500"):
        await service.enqueue(1, track("extra"))
    assert cache.pins["extra"] == 0
    await service.shutdown()
    assert not any(cache.pins.values())


async def test_auth_failure_stops_sequence_with_one_notice(setup):
    service, loader, _, _, listener, output = setup
    loader.load = AsyncMock(side_effect=YouTubeAuthRequired())
    await service.enqueue(1, [track("a"), track("b"), track("c")], output)
    await settle()
    errors = [event for event in listener.events if event[0] == "error"]
    assert len(errors) == 1
    assert await service.snapshot(1) is None
    await service.shutdown()


async def test_automatic_next_auth_failure_is_silent(setup):
    service, loader, _, _, listener, output = setup
    await service.enqueue(1, [track("a"), track("b")], output)
    await settle()

    async def load(item):
        raise YouTubeAuthRequired()

    loader.load = load
    output.plays[0][1]["after"](None)
    await settle()
    assert not [event for event in listener.events if event[0] == "error"]
    await service.shutdown()


@pytest.fixture
def setup():
    loader, cache, clock, listener, output = Loader(), Cache(), Clock(), Listener(), Output()
    service = MusicPlayerService(loader, cache, clock, Random(), listener, idle_seconds=0.02)
    return service, loader, cache, clock, listener, output


@pytest.mark.asyncio
async def test_cancel_load_and_ignore_old_callback(setup):
    service, loader, cache, _, _, output = setup
    loader.block["a"] = asyncio.Event()
    await service.enqueue(1, [track("a"), track("b")], output)
    await settle()
    await asyncio.wait_for(service.skip(1), 0.2)
    await settle()
    assert output.plays[-1][0] == "b"
    callback = output.plays[-1][1]["after"]
    await service.seek(1, 10)
    await settle()
    await asyncio.to_thread(callback, None)
    await settle()
    assert (await service.snapshot(1)).current.id == "b"
    await service.stop(1)
    assert not any(cache.pins.values())
    await service.shutdown()


@pytest.mark.asyncio
async def test_progress_volume_history_and_pins(setup):
    service, _, cache, clock, _, output = setup
    a, b = track("a"), track("b")
    await service.enqueue(1, [a, b, b], output)
    await settle()
    clock.value += timedelta(seconds=12)
    await service.set_volume(1, 35)
    await settle()
    assert output.plays[-1][1]["seek"] == 12
    assert output.plays[-1][1]["volume"] == 35
    await service.skip(1)
    await settle()
    await service.previous(1)
    await settle()
    assert (await service.snapshot(1)).current == a
    assert cache.pins == {"a": 1, "b": 2}
    await service.remove(1, 0)
    await service.clear(1)
    await service.stop(1)
    assert not any(cache.pins.values())
    await service.shutdown()


@pytest.mark.asyncio
async def test_failures_terminate_queue_loop_and_idle_disconnect(setup):
    service, loader, cache, _, listener, output = setup
    loader.failed = {"a", "b"}
    loader.block["a"] = asyncio.Event()
    await service.enqueue(1, [track("a"), track("b")], output)
    await service.set_loop(1, LoopMode.QUEUE)
    loader.block["a"].set()
    await settle()
    assert (await service.snapshot(1)).current is None
    await asyncio.sleep(0.04)
    await settle()
    assert output.disconnected
    assert await service.snapshot(1) is None
    assert not any(cache.pins.values())
    assert len([event for event in listener.events if event[0] == "error"]) == 2
    await service.shutdown()


@pytest.mark.asyncio
async def test_pause_resume_queue_operations_and_shutdown(setup):
    service, _, cache, clock, _, output = setup
    await service.enqueue(1, [track("a"), track("b"), track("c"), track("d")], output)
    await settle()
    clock.value += timedelta(seconds=5)
    await service.pause(1)
    clock.value += timedelta(seconds=10)
    assert (await service.snapshot(1)).position == 5
    await service.seek(1, 20)
    await settle()
    assert (await service.snapshot(1)).paused
    await service.resume(1)
    await service.move(1, 2, 0)
    await service.shuffle(1)
    assert len((await service.snapshot(1)).queue) == 3
    await service.shutdown()
    assert output.disconnected
    assert not any(cache.pins.values())


@pytest.mark.asyncio
async def test_alone_disconnects_even_while_playing(setup):
    service, _, cache, _, _, output = setup
    await service.enqueue(1, track("a"), output)
    await settle()
    await service.set_listeners(1, 0)
    await asyncio.sleep(0.04)
    assert await service.snapshot(1) is None
    assert output.disconnected
    assert not any(cache.pins.values())
    await service.shutdown()


async def test_paused_with_listeners_keeps_queue_until_pause_limit(setup):
    service, _, cache, _, listener, output = setup
    service.max_pause_seconds = 0.12
    await service.enqueue(1, [track("a"), track("b")], output)
    await service.set_listeners(1, 1)
    await settle()
    await service.pause(1)
    await asyncio.sleep(0.04)
    assert (await service.snapshot(1)).queue == (track("b"),)
    assert not output.disconnected
    await asyncio.sleep(0.12)
    assert await service.snapshot(1) is None
    assert ("idle_expired", (1, "pausa prolongada")) in listener.events
    assert not any(cache.pins.values())
    await service.shutdown()


async def test_paused_without_listeners_uses_normal_idle_limit(setup):
    service, _, _, _, listener, output = setup
    await service.enqueue(1, track("a"), output)
    await service.set_listeners(1, 1)
    await service.pause(1)
    await service.set_listeners(1, 0)
    await asyncio.sleep(0.04)
    assert output.disconnected
    assert ("idle_expired", (1, "sem ouvintes")) in listener.events
    await service.shutdown()


async def test_three_consecutive_failures_stop_and_release_queue(setup):
    service, loader, cache, _, listener, output = setup
    loader.failed = {str(i) for i in range(100)}
    await service.enqueue(1, [track(str(i)) for i in range(100)], output)
    await settle()
    errors = [args for name, args in listener.events if name == "error"]
    assert [args[1].id for args in errors] == ["0", "1", "2"]
    assert type(errors[-1][2]).__name__ == "ConsecutivePlaybackFailures"
    assert await service.snapshot(1) is None
    assert output.disconnected and not any(cache.pins.values())
    await service.set_listeners(1, 1)
    with pytest.raises(ValueError, match="Não há música"):
        await service.pause(1)
    await service.shutdown()
