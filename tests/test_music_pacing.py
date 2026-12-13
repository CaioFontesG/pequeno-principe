from types import SimpleNamespace
from unittest.mock import Mock

import discord.player
import pytest

from pequeno_principe.infra import music_discord


class Clock:
    def __init__(self):
        self.now = 0.0
        self.on_sleep = None

    def perf_counter(self):
        return self.now

    def sleep(self, delay):
        self.now += delay
        if self.on_sleep:
            self.on_sleep()


class Source(discord.AudioSource):
    def __init__(self, clock, delays=(), error=None):
        self.clock = clock
        self.delays = iter(delays)
        self.frames = iter([bytes([i]) for i in range(1, 9)])
        self._current_error = error
        self.cleaned = False

    def read(self):
        self.clock.now += next(self.delays, 0)
        return next(self.frames, b"")

    def is_opus(self):
        return True

    def cleanup(self):
        self.cleaned = True


def make_player(monkeypatch, delays=(), error=None):
    clock = Clock()
    monkeypatch.setattr(discord.player, "time", clock)
    monkeypatch.setattr(music_discord, "time", clock)
    sent = []
    voice = SimpleNamespace(
        send_audio_packet=lambda data, *, encode: sent.append((clock.now, data, encode)),
        is_connected=lambda: True,
    )
    source = Source(clock, delays, error)
    wrapped = music_discord.PacedAudioSource(source, voice)
    after = Mock()
    player = discord.player.AudioPlayer(wrapped, voice, after=after)
    voice._player = player
    monkeypatch.setattr(player, "_speak", lambda speaking: None)
    monkeypatch.setattr(player, "send_silence", lambda: None)
    return clock, voice, source, wrapped, player, sent, after


def test_real_player_recovers_from_stall(monkeypatch):
    _, _, source, _, player, sent, after = make_player(monkeypatch, [0, 0, 0, 1])
    player.run()
    assert [data for _, data, _ in sent] == [bytes([i]) for i in range(1, 9)]
    assert all(not encode for _, _, encode in sent)
    assert all(sent[i + 1][0] - sent[i][0] >= 0.0199 for i in range(3, 7))
    after.assert_called_once_with(None)
    assert source.cleaned


def test_send_stall_does_not_cause_back_to_back_packets(monkeypatch):
    clock, voice, _, _, player, sent, _ = make_player(monkeypatch)

    def send(data, *, encode):
        if len(sent) == 2:
            clock.now += 0.1
        sent.append((clock.now, data, encode))

    voice.send_audio_packet = send
    player.run()
    assert len(sent) == 8
    assert all(sent[i + 1][0] - sent[i][0] >= 0.0199 for i in range(2, 7))


def test_resume_during_reanchor_does_not_cause_back_to_back_packets(monkeypatch):
    clock, _, _, _, player, sent, _ = make_player(monkeypatch, [0, 0, 0, 0.1])
    original_counter = clock.perf_counter
    interleaved = False
    subtractions = 0

    class ResumeDuringSubtract(float):
        def __sub__(self, other):
            nonlocal interleaved, subtractions
            subtractions += 1
            if subtractions == 2:
                interleaved = True
                clock.now += 0.1
                player.resume()
            return super().__sub__(other)

    def counter():
        value = original_counter()
        if player.loops == 3 and not interleaved:
            return ResumeDuringSubtract(value)
        return value

    monkeypatch.setattr(clock, "perf_counter", counter)
    player.run()
    assert interleaved
    assert len(sent) == 8
    assert all(sent[i + 1][0] - sent[i][0] >= 0.0199 for i in range(3, 7))


def test_small_lateness_does_not_reanchor(monkeypatch):
    _, _, _, _, player, sent, _ = make_player(monkeypatch, [0, 0, 0, 0.04])
    player.run()
    assert player._start == 0
    assert sent[4][0] == pytest.approx(sent[3][0])


def test_pause_resume_resets_schedule(monkeypatch):
    clock, _, _, _, player, sent, _ = make_player(monkeypatch)

    def pause_once():
        clock.on_sleep = None
        player.pause()
        clock.now += 1
        player.resume()

    clock.on_sleep = pause_once
    player.run()
    assert sent[1][0] == pytest.approx(1.04)
    assert sent[2][0] - sent[1][0] == pytest.approx(0.04)


def test_warning_rate_limit_and_source_error(monkeypatch, caplog):
    error = RuntimeError("source error")
    _, _, source, _, player, _, after = make_player(monkeypatch, [1, 1, 1, 61], error)
    player.run()
    assert len(caplog.records) == 2
    assert "2 ocorrências suprimidas" in caplog.records[1].message
    assert "atrasado em" in caplog.records[0].message
    after.assert_called_once_with(error)
    assert source.cleaned


def test_missing_or_different_player_is_ignored():
    clock = Clock()
    source = Source(clock)
    voice = SimpleNamespace()
    wrapped = music_discord.PacedAudioSource(source, voice)
    assert wrapped.read() == b"\x01"
    voice._player = SimpleNamespace(source=object())
    assert wrapped.read() == b"\x02"
