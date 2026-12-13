import logging
import os
import re
import threading
import time

import discord

from pequeno_principe.infra.music_ffmpeg import ffmpeg_executable

log = logging.getLogger(__name__)


class PacedAudioSource(discord.AudioSource):
    def __init__(self, source, voice):
        self.source = source
        self.voice = voice
        self._last_warning = None
        self._suppressed = 0

    @property
    def _current_error(self):
        return self.source._current_error

    def read(self):
        data = self.source.read()
        if not data:
            return data
        try:
            player = self.voice._player
        except AttributeError:
            return data
        if player is None or player.source is not self:
            return data
        now = time.perf_counter()
        ideal = player._start + player.DELAY * (player.loops + 1) if player.loops else player._start
        lateness = now - ideal
        if lateness > 0.05:
            time.sleep(player.DELAY)
            player._start = time.perf_counter() - player.DELAY * (player.loops + 1)
            if self._last_warning is None or now - self._last_warning >= 60:
                log.warning(
                    "Áudio atrasado em %.3f s; %d ocorrências suprimidas",
                    lateness,
                    self._suppressed,
                )
                self._last_warning = now
                self._suppressed = 0
            else:
                self._suppressed += 1
        return data

    def is_opus(self):
        return self.source.is_opus()

    def cleanup(self):
        self.source.cleanup()


def redact_ffmpeg_diagnostics(text: str) -> str:
    text = re.sub(r"(?i)\b(?:https?|ftp)://[^\s\"'<>]+", "[URL redigida]", text)
    text = re.sub(
        r"(?im)\b(?:cookie|authorization|proxy-authorization|set-cookie)\s*[:=][^\r\n]*",
        "[cabeçalho redigido]",
        text,
    )
    text = re.sub(
        r"(?m)^\s*(?!error\s*:|warning\s*:)[\w-]+\s*:[^\r\n]*",
        "[cabeçalho redigido]",
        text,
        flags=re.I,
    )
    return re.sub(r"\?[^\s\"'<>]+", "?[redigido]", text)


def _drain_ffmpeg_errors(pipe):
    tail = b""
    truncated = False
    with pipe:
        while chunk := pipe.read(8192):
            truncated |= len(tail) + len(chunk) > 2000
            tail = (tail + chunk)[-2000:]
    if truncated:
        tail = tail.partition(b"\n")[2]
    if tail:
        log.warning("ffmpeg: %s", redact_ffmpeg_diagnostics(tail.decode("utf-8", "replace")))


class DiscordAudioOutput:
    def __init__(self, voice):
        self.voice = voice

    def bitrate(self):
        return getattr(getattr(self.voice, "channel", None), "bitrate", None)

    async def play(self, source, *, seek, volume, bitrate, after):
        state = getattr(self.voice, "_connection", None)
        log.info(
            "Voz: canal=%s DAVE=%s pronto=%s modo=%s",
            getattr(getattr(self.voice, "channel", None), "id", None),
            getattr(state, "dave_protocol_version", None),
            getattr(state, "can_encrypt", None),
            getattr(state, "mode", None),
        )
        before = "-nostdin -threads 1 -loglevel warning"
        if source.lower().startswith(("http://", "https://")):
            before += " -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
        if seek:
            before += f" -ss {float(seek)}"
        read_fd, write_fd = os.pipe()
        reader = os.fdopen(read_fd, "rb")
        try:
            with os.fdopen(write_fd, "wb") as writer:
                audio = discord.FFmpegOpusAudio(
                    source,
                    executable=ffmpeg_executable(),
                    bitrate=max(1, min(bitrate, 128000) // 1000),
                    before_options=before,
                    options=f"-vn -threads 1 -filter:a volume={volume / 100:.2f}",
                    stderr=writer,
                )
        except BaseException:
            reader.close()
            raise
        threading.Thread(target=_drain_ffmpeg_errors, args=(reader,), daemon=True).start()
        audio = PacedAudioSource(audio, self.voice)
        try:
            self.voice.play(audio, after=after)
        except BaseException:
            audio.cleanup()
            raise

    async def stop(self):
        self.voice.stop()

    async def pause(self):
        self.voice.pause()

    async def resume(self):
        self.voice.resume()

    async def disconnect(self):
        if self.voice.is_connected():
            await self.voice.disconnect(force=True)
