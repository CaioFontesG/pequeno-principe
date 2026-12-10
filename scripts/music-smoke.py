"""Smoke de áudio real, sem conexão ao Discord; requer acesso público à faixa."""

import asyncio
import ctypes.util
import importlib.metadata
import logging
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

import discord

from pequeno_principe.infra.music_discord import DiscordAudioOutput
from pequeno_principe.infra.music_loaders import DownloadTrackLoader, StreamTrackLoader
from pequeno_principe.infra.music_ytdlp import YTDLPResolver


async def main():
    logging.basicConfig(level=logging.WARNING)
    for package in ("davey", "discord.py", "PyNaCl", "yt-dlp"):
        print(f"{package}: {importlib.metadata.version(package)}", flush=True)
    print(f"has_dave: {discord.voice_client.has_dave}", flush=True)
    print(f"libopus: {ctypes.util.find_library('opus')}", flush=True)

    resolver = YTDLPResolver()
    tracks = await resolver.resolve("https://www.youtube.com/watch?v=j9V78UbdzWI", 0)
    directory = tempfile.TemporaryDirectory()

    class Cache:
        async def lookup(self, track):
            return None

        def destination(self, track):
            return Path(directory.name) / "audio"

        async def reserve(self, size):
            return True

        async def store(self, track, size):
            pass

        async def cleanup(self):
            pass

        async def release(self, size):
            pass

    stream = StreamTrackLoader(resolver)

    class Voice:
        def __init__(self):
            self.client = SimpleNamespace(loop=asyncio.get_running_loop())
            self.ws = SimpleNamespace(speak=self.speak)
            self.packets = 0
            self.timeout = 5

        async def speak(self, state):
            pass

        def is_connected(self):
            return True

        def send_audio_packet(self, data, *, encode):
            if data and data != b"\xf8\xff\xfe":
                self.packets += 1
                if self.packets >= 10:
                    self.player.stop()

        def play(self, audio, *, after):
            self.player = discord.player.AudioPlayer(audio, self, after=after)
            self.player.start()

    try:
        for name, loader in (
            ("download", DownloadTrackLoader(Cache(), stream)),
            ("stream", stream),
        ):
            source = await loader.load(tracks[0])
            done = threading.Event()
            voice = Voice()
            errors = []

            def after(error, errors=errors, done=done):
                errors.append(error)
                done.set()

            await DiscordAudioOutput(voice).play(
                source, seek=0, volume=50, bitrate=96000, after=after
            )
            try:
                assert await asyncio.to_thread(done.wait, 45), "reprodução excedeu 45 segundos"
            finally:
                voice.player.stop()
                await asyncio.to_thread(voice.player.join, 5)
            assert errors == [None], f"erro de reprodução: {errors}"
            assert voice.packets > 0, f"{name}: nenhum pacote de áudio produzido"
            print(f"{name}: {voice.packets} pacotes de áudio", flush=True)
    finally:
        directory.cleanup()


asyncio.run(main())
