import wave
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from pequeno_principe.bot.features.music import Music
from pequeno_principe.domain.music_queue import MusicQueue, Track, parse_position
from pequeno_principe.infra.music_discord import (
    DiscordAudioOutput,
    PacedAudioSource,
    _drain_ffmpeg_errors,
    redact_ffmpeg_diagnostics,
)


def test_ffmpeg_diagnostics_do_not_expose_secrets(caplog):
    secret = b"https://example.com/?signature=secret Cookie: private\n"
    pipe = BytesIO(secret * 10000 + b"HTTP error 403 Forbidden\n")
    _drain_ffmpeg_errors(pipe)
    assert pipe.closed
    assert "HTTP error 403 Forbidden" in caplog.text
    assert "secret" not in caplog.text
    assert "private" not in caplog.text


def test_redact_ffmpeg_diagnostics():
    result = redact_ffmpeg_diagnostics(
        "[http] HTTP error 403 Forbidden\nhttps://example.org/x?token=secret\n"
        "Cookie: private\nAuthorization: bearer secret\nX-Api-Key: key\n"
        "path" + "?token=secret\n"
    )
    assert "HTTP error 403 Forbidden" in result
    assert all(value not in result for value in ("example.org", "secret", "private", "key"))


def test_empty_ffmpeg_diagnostics_are_not_logged(caplog):
    _drain_ffmpeg_errors(BytesIO())
    assert not caplog.records


@pytest.mark.parametrize(("value", "expected"), [("90", 90), ("1:30", 90), ("1:02:03", 3723)])
def test_parse_position(value, expected):
    assert parse_position(value) == expected


@pytest.mark.parametrize("value", ["", "-1", "1:60", "1:2:60", "1:2:3:4", "１２"])
def test_invalid_position(value):
    with pytest.raises(ValueError):
        parse_position(value)


def test_history_is_bounded():
    queue = MusicQueue()
    for i in range(100):
        queue.current = Track(str(i), "url", 1)
        queue.advance()
    assert len(queue.history) == 50
    assert queue.history[0].title == "50"


async def test_ffmpeg_command_and_real_audio(tmp_path, monkeypatch):
    source = tmp_path / "tone.wav"
    with wave.open(str(source), "wb") as output:
        output.setparams((1, 2, 48000, 4800, "NONE", "not compressed"))
        output.writeframes(b"\0\0" * 4800)
    voice = Mock()
    callback = Mock()
    adapter = DiscordAudioOutput(voice)
    await adapter.play(str(source), seek=0, volume=50, bitrate=96000, after=callback)
    audio = voice.play.call_args.args[0]
    assert isinstance(audio, PacedAudioSource)
    assert isinstance(audio.source, discord.FFmpegOpusAudio)
    command = audio.source._process.args
    assert command.count("-c:a") == command.count("-b:a") == 1
    assert command[command.index("-c:a") + 1] == "libopus"
    assert command[command.index("-b:a") + 1] == "96k"
    assert command[command.index("-filter:a") + 1] == "volume=0.50"
    assert audio.read()
    audio.cleanup()
    assert voice.play.call_args.kwargs["after"] is callback

    captured = {}

    def fake_audio(source, **kwargs):
        captured.update(kwargs)
        return Mock()

    monkeypatch.setattr(discord, "FFmpegOpusAudio", fake_audio)
    await adapter.play(
        "https://example.com/audio", seek=12, volume=80, bitrate=256000, after=callback
    )
    assert "-reconnect_streamed 1" in captured["before_options"]
    assert "-ss 12.0" in captured["before_options"]
    assert captured["bitrate"] == 128


async def test_voice_permissions_and_other_channel():
    cog = object.__new__(Music)
    channel = Mock()
    channel.permissions_for.return_value = SimpleNamespace(connect=True, speak=True)
    guild = SimpleNamespace(voice_client=None, me=object())
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)), guild=guild
    )
    assert await cog.voice_check(interaction) is None
    guild.voice_client = SimpleNamespace(channel=object())
    with pytest.raises(ValueError, match="outro canal"):
        await cog.voice_check(interaction)
    guild.voice_client = None
    channel.permissions_for.return_value.speak = False
    with pytest.raises(ValueError, match="conectar e falar"):
        await cog.voice_check(interaction)
    interaction.user.voice = None
    with pytest.raises(ValueError, match="Entre"):
        await cog.voice_check(interaction)


async def test_forced_move_disconnects_player():
    cog = object.__new__(Music)
    cog.bot = SimpleNamespace(user=SimpleNamespace(id=7))
    cog.player = SimpleNamespace(disconnect=AsyncMock())
    member = SimpleNamespace(id=7, guild=SimpleNamespace(id=42, voice_client=None))
    await cog.on_voice_state_update(
        member, SimpleNamespace(channel=object()), SimpleNamespace(channel=None)
    )
    cog.player.disconnect.assert_awaited_once_with(42)


async def test_autocomplete_uses_short_canonical_url():
    cog = object.__new__(Music)
    track = Track(
        "Uma música",
        "https://www.youtube.com/watch" + "?v=abcdefghijk&extra=ignored",
        1,
        "youtube",
        "abcdefghijk",
    )
    cog.autocomplete = SimpleNamespace(search=AsyncMock(return_value=[track]))
    choices = await cog.suggestions(SimpleNamespace(user=SimpleNamespace(id=1)), "musica")
    assert choices[0].value == "https://youtu.be/abcdefghijk"
    assert choices[0].name == "Uma música — Canal desconhecido (--:--)"


async def test_bot_move_recounts_without_disconnect():
    cog = object.__new__(Music)
    cog.bot = SimpleNamespace(user=SimpleNamespace(id=7))
    cog.player = SimpleNamespace(disconnect=AsyncMock(), set_listeners=AsyncMock())
    channel = SimpleNamespace(members=[SimpleNamespace(bot=False), SimpleNamespace(bot=True)])
    member = SimpleNamespace(id=7, guild=SimpleNamespace(id=42, voice_client=None))
    await cog.on_voice_state_update(
        member, SimpleNamespace(channel=object()), SimpleNamespace(channel=channel)
    )
    cog.player.disconnect.assert_not_awaited()
    cog.player.set_listeners.assert_awaited_once_with(42, 1)
