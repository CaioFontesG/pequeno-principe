import asyncio
import contextlib
import logging
from weakref import WeakValueDictionary

import discord

from pequeno_principe.bot.responses import embed
from pequeno_principe.domain.music_queue import LoopMode

log = logging.getLogger(__name__)


def time_text(seconds):
    if seconds is None:
        return "--:--"
    seconds = max(0, int(seconds))
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def progress_bar(position, duration):
    ratio = min(1, max(0, position / duration)) if duration and duration > 0 else 0
    index = min(11, int(ratio * 11))
    return "━" * index + "●" + "─" * (11 - index)


def render_panel(snapshot):
    if not snapshot or not snapshot.current:
        return embed("A fila acabou. Peça outra música com `/tocar`! ✨", title="Até a próxima")
    track = snapshot.current
    state = "Carregando" if snapshot.loading else "Pausado" if snapshot.paused else "Tocando"
    title = discord.utils.escape_markdown(track.title[:240])
    url = track.url if track.url.startswith(("https://", "http://")) else None
    result = embed("", title="🎶  Tocando agora")
    result.description = f"**[{title}]({url})**" if url else f"**{title}**"
    artist = discord.utils.escape_markdown((track.artist or "Artista desconhecido")[:200])
    result.description += f"\n{artist}\n\n`{progress_bar(snapshot.position, snapshot.duration)}`\n"
    result.description += f"`{time_text(snapshot.position)} / {time_text(snapshot.duration)}`"
    result.add_field(name="Estado", value=state, inline=True)
    result.add_field(name="Volume", value=f"{snapshot.volume}%", inline=True)
    result.add_field(name="Loop", value=str(snapshot.loop).capitalize(), inline=True)
    result.add_field(
        name="Pedido por",
        value="Rádio" if track.radio_seed_title else f"<@{track.requester_id}>",
        inline=False,
    )
    upcoming = "\n".join(
        f"`{i}.` {discord.utils.escape_markdown(t.title[:150])}"
        for i, t in enumerate(snapshot.queue[:3], 1)
    )
    result.add_field(name="A seguir", value=upcoming or "A fila está vazia.", inline=False)
    if track.thumbnail.startswith(("https://", "http://")):
        result.set_image(url=track.thumbnail)
    result.set_footer(text="Pequeno Príncipe • música para compartilhar")
    return result


class PanelView(discord.ui.View):
    def __init__(self, music):
        super().__init__(timeout=None)
        self.music = music
        for emoji, action in (
            ("⏮", "previous"),
            ("⏯", "toggle"),
            ("⏭", "skip"),
            ("⏹", "stop"),
            ("🔁", "loop"),
            ("🔀", "shuffle"),
            ("🔉", "down"),
            ("🔊", "up"),
            ("📜", "queue"),
        ):
            button = discord.ui.Button(emoji=emoji, custom_id=f"music_panel:{action}")
            button.callback = self.callback_for(action)
            self.add_item(button)

    def callback_for(self, action):
        async def callback(interaction):
            await interaction.response.defer()
            controller = self.music.panel
            current = controller.messages.get(interaction.guild_id)
            if not current or current.id != interaction.message.id:
                return await interaction.followup.send(
                    "Este painel é antigo. Use /tocando.", ephemeral=True
                )
            voice = interaction.guild.voice_client
            user_channel = getattr(getattr(interaction.user, "voice", None), "channel", None)
            if not voice or not user_channel or voice.channel != user_channel:
                return await interaction.followup.send(
                    "Entre no mesmo canal de voz que eu para usar os controles.", ephemeral=True
                )
            try:
                player = self.music.player
                snapshot = await player.snapshot(interaction.guild_id)
                if not snapshot or not snapshot.current:
                    raise ValueError("Não há música tocando agora.")
                if action == "queue":
                    from pequeno_principe.bot.features.music import QueueView

                    view = QueueView(snapshot.queue, interaction.user.id)
                    return await interaction.followup.send(
                        embed=view.page_embed(), view=view, ephemeral=True
                    )
                if action == "stop":
                    from pequeno_principe.bot.features.music import Confirm

                    async def stop(confirmation):
                        voice = confirmation.guild.voice_client
                        user_channel = getattr(
                            getattr(confirmation.user, "voice", None), "channel", None
                        )
                        if not voice or not user_channel or voice.channel != user_channel:
                            raise ValueError("Entre no mesmo canal de voz que eu.")
                        await player.stop(confirmation.guild_id)
                        await confirmation.followup.send("Reprodução encerrada.", ephemeral=True)

                    return await interaction.followup.send(
                        embed=embed("Parar a música e sair do canal?"),
                        view=Confirm(interaction.user.id, stop),
                        ephemeral=True,
                    )
                if action == "toggle":
                    await (player.resume if snapshot.paused else player.pause)(interaction.guild_id)
                elif action == "loop":
                    modes = list(LoopMode)
                    await player.set_loop(
                        interaction.guild_id, modes[(modes.index(snapshot.loop) + 1) % len(modes)]
                    )
                elif action in ("up", "down"):
                    await player.set_volume(
                        interaction.guild_id,
                        max(0, min(100, snapshot.volume + (10 if action == "up" else -10))),
                    )
                else:
                    await getattr(player, action)(interaction.guild_id)
                await controller.refresh(interaction.guild_id)
            except (ValueError, IndexError) as exc:
                await interaction.followup.send(
                    str(exc) or "Não consegui aplicar esse controle agora.", ephemeral=True
                )

        return callback


class PanelController:
    def __init__(self, music, repository):
        self.music, self.repository = music, repository
        self.messages = {}
        self.tracks = {}
        self.locks = WeakValueDictionary()
        self.updates = {}
        self.timers = {}
        self.dirty = set()
        self.restore_task = None

    def start_restore(self):
        self.restore_task = asyncio.create_task(self.restore())

    def lock(self, guild_id):
        return self.locks.setdefault(guild_id, asyncio.Lock())

    async def restore(self):
        try:
            rows = await self.repository.all()
        except Exception:
            log.exception("Não foi possível restaurar os painéis de música")
            return
        for guild_id, channel_id, message_id in rows:
            try:
                channel = self.music.bot.get_channel(
                    channel_id
                ) or await self.music.bot.fetch_channel(channel_id)
                message = await channel.fetch_message(message_id)
                await message.edit(view=None)
            except discord.NotFound, discord.Forbidden:
                await self.repository.delete(guild_id)
            except Exception:
                log.exception("Não foi possível restaurar o painel do servidor %s", guild_id)
            else:
                await self.repository.delete(guild_id)

    def request(self, guild_id):
        self.dirty.add(guild_id)
        if guild_id not in self.updates or self.updates[guild_id].done():
            self.updates[guild_id] = asyncio.create_task(self._delayed(guild_id))

    async def _delayed(self, guild_id):
        while guild_id in self.dirty:
            await asyncio.sleep(0.3)
            self.dirty.discard(guild_id)
            await self.refresh(guild_id)

    async def _ticker(self, guild_id):
        try:
            while True:
                await asyncio.sleep(15)
                await self.refresh(guild_id)
                if self.timers.get(guild_id) is not asyncio.current_task():
                    return
        except asyncio.CancelledError:
            pass

    def timer(self, guild_id, active):
        task = self.timers.get(guild_id)
        if active and (not task or task.done()):
            self.timers[guild_id] = asyncio.create_task(self._ticker(guild_id))
        elif not active and task:
            self.timers.pop(guild_id, None)
            if task is not asyncio.current_task():
                task.cancel()

    async def refresh(self, guild_id, *, repost=False):
        async with self.lock(guild_id):
            snapshot = await self.music.player.snapshot(guild_id)
            track = snapshot.current if snapshot else None
            self.timer(guild_id, bool(track and not snapshot.paused and not snapshot.loading))
            channel = self.music.channels.get(guild_id)
            message = self.messages.get(guild_id)
            changed = track is not None and self.tracks.get(guild_id) is not track
            if message and (repost or changed or (channel and message.channel.id != channel.id)):
                try:
                    await message.delete()
                except discord.HTTPException:
                    with contextlib.suppress(discord.HTTPException):
                        await message.edit(view=None)
                self.messages.pop(guild_id, None)
                await self.repository.delete(guild_id)
                message = None
            view = PanelView(self.music) if track else None
            try:
                if message:
                    await message.edit(
                        embed=render_panel(snapshot),
                        view=view,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                elif channel and snapshot:
                    message = await channel.send(
                        embed=render_panel(snapshot),
                        view=view,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                    self.messages[guild_id] = message
                    await self.repository.save(guild_id, channel.id, message.id)
                self.tracks[guild_id] = track
            except discord.HTTPException:
                self.messages.pop(guild_id, None)
                await self.repository.delete(guild_id)
                self.timer(guild_id, False)

    async def close(self):
        tasks = list(self.updates.values()) + list(self.timers.values())
        if self.restore_task:
            tasks.append(self.restore_task)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def forget(self, guild_id):
        self.dirty.discard(guild_id)
        self.timer(guild_id, False)
        task = self.updates.pop(guild_id, None)
        if task and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        async with self.lock(guild_id):
            self.messages.pop(guild_id, None)
            self.tracks.pop(guild_id, None)
        await self.repository.delete(guild_id)
