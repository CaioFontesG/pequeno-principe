import discord

from pequeno_principe.infra.music_ffmpeg import ffmpeg_executable


class DiscordAudioOutput:
    def __init__(self, voice):
        self.voice = voice

    async def play(self, source, *, seek, volume, bitrate, after):
        before = "-nostdin -threads 1"
        if source.lower().startswith(("http://", "https://")):
            before += " -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
        if seek:
            before += f" -ss {float(seek)}"
        audio = discord.FFmpegOpusAudio(
            source,
            executable=ffmpeg_executable(),
            bitrate=max(1, min(bitrate, 128000) // 1000),
            before_options=before,
            options=f"-vn -threads 1 -filter:a volume={volume / 100:.2f}",
        )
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
