import asyncio
import contextlib
import logging

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.music_panel import PanelController, PanelView, time_text
from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.music_errors import MusicError
from pequeno_principe.domain.music_queue import LoopMode, parse_position
from pequeno_principe.services.music_autocomplete import MusicAutocomplete
from pequeno_principe.services.music_player import ConsecutivePlaybackFailures

log = logging.getLogger(__name__)


class Confirm(discord.ui.View):
    def __init__(self, owner, action):
        super().__init__(timeout=60)
        self.owner, self.action = owner, action
        self.message = None

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(content="⏰ Confirmação expirada", embed=None, view=self)

    @discord.ui.button(label="Confirmar", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Esta confirmação pertence a outra pessoa.", ephemeral=True
            )
        await interaction.response.defer(ephemeral=True)
        self.stop()
        try:
            await self.action(interaction)
        except (ValueError, IndexError, MusicError) as exc:
            await respond(interaction, str(exc) or "Não foi possível concluir a ação.")
        finally:
            await interaction.edit_original_response(view=None)

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Esta confirmação pertence a outra pessoa.", ephemeral=True
            )
        self.stop()
        await interaction.response.edit_message(content="Cancelado.", embed=None, view=None)


class QueueView(discord.ui.View):
    def __init__(self, tracks, owner):
        super().__init__(timeout=180)
        self.tracks, self.owner, self.page = tracks, owner, 0
        self.update()

    def update(self):
        self.previous.disabled = self.page == 0
        self.next_page.disabled = (self.page + 1) * 10 >= len(self.tracks)

    def page_embed(self):
        start = self.page * 10
        lines = [
            f"{i + 1}. {'🎲 ' if track.radio_seed_title else ''}"
            f"{discord.utils.escape_markdown(track.title[:150])}"
            for i, track in enumerate(self.tracks[start : start + 10], start)
        ]
        return embed(
            "\n".join(lines) or "A fila está vazia.", title=f"Fila • página {self.page + 1}"
        )

    async def interaction_check(self, interaction):
        if interaction.user.id == self.owner:
            return True
        await interaction.response.send_message(
            "Esta fila pertence a outra pessoa.", ephemeral=True
        )
        return False

    @discord.ui.button(label="Anterior")
    async def previous(self, interaction, button):
        self.page -= 1
        self.update()
        await interaction.response.edit_message(embed=self.page_embed(), view=self)

    @discord.ui.button(label="Próxima")
    async def next_page(self, interaction, button):
        self.page += 1
        self.update()
        await interaction.response.edit_message(embed=self.page_embed(), view=self)


@app_commands.guild_only()
class Music(commands.Cog):
    def __init__(self, bot, container):
        self.bot, self.container = bot, container
        self.player = container.create_music_player(self)
        self.autocomplete = MusicAutocomplete(container.music_resolver)
        self.channels = {}
        self.panel = PanelController(self, container.music_panels)

    async def cog_unload(self):
        await self.autocomplete.close()
        await self.player.shutdown()
        await self.panel.close()

    async def track_started(self, guild_id, track):
        self.panel.request(guild_id)

    async def state_changed(self, guild_id):
        self.panel.request(guild_id)

    async def queue_finished(self, guild_id):
        self.panel.request(guild_id)

    async def disconnected(self, guild_id):
        if await self.player.snapshot(guild_id):
            return
        await self.panel.refresh(guild_id)
        self.channels.pop(guild_id, None)
        await self.panel.forget(guild_id)

    async def idle_expired(self, guild_id, reason):
        channel = self.channels.get(guild_id)
        if channel:
            with contextlib.suppress(discord.HTTPException):
                await channel.send(embed=embed(f"Reprodução encerrada por inatividade: {reason}."))

    async def error(self, guild_id, track, error):
        log.warning("Falha ao reproduzir música", exc_info=error)
        if track.radio_seed_title and not isinstance(error, ConsecutivePlaybackFailures):
            return
        channel = self.channels.get(guild_id)
        if channel:
            with contextlib.suppress(discord.HTTPException):
                snapshot = await self.player.snapshot(guild_id)
                detail = (
                    "A reprodução foi encerrada após três falhas consecutivas. "
                    "Tente novamente mais tarde."
                    if isinstance(error, ConsecutivePlaybackFailures)
                    else "Vou tentar a próxima faixa."
                    if snapshot
                    and (snapshot.queue or (snapshot.current and snapshot.current != track))
                    else "O rádio tentará uma sugestão."
                    if snapshot and snapshot.radio_enabled
                    else "Aguardando um novo pedido com /tocar."
                )
                title = discord.utils.escape_markdown(track.title[:200])
                await channel.send(
                    embed=embed(f"Não consegui reproduzir **{title}**. {detail}"),
                    allowed_mentions=discord.AllowedMentions.none(),
                )

    async def voice_check(self, interaction, *, connect=False):
        channel = getattr(getattr(interaction.user, "voice", None), "channel", None)
        if channel is None:
            raise ValueError("Entre em um canal de voz primeiro.")
        if isinstance(channel, discord.StageChannel):
            raise ValueError("Canais de palco ainda não são suportados.")
        voice = interaction.guild.voice_client
        if voice and voice.channel != channel:
            raise ValueError("Já estou em outro canal de voz deste servidor.")
        perms = channel.permissions_for(interaction.guild.me)
        if not perms.connect or not perms.speak:
            raise ValueError("Preciso das permissões de conectar e falar no canal de voz.")
        if connect and voice is None:
            try:
                voice = await asyncio.wait_for(channel.connect(timeout=15), timeout=20)
            except (TimeoutError, discord.ClientException, discord.HTTPException, OSError) as exc:
                raise ValueError("Não consegui conectar ao canal de voz. Tente novamente.") from exc
        return voice

    async def ready(self, interaction):
        await self.voice_check(interaction)
        if not await self.player.snapshot(interaction.guild_id):
            raise ValueError("Não há música em reprodução neste servidor.")

    async def interaction_error(self, interaction, error):
        original = getattr(error, "original", error)
        if isinstance(original, (ValueError, IndexError, MusicError)):
            await respond(interaction, str(original) or "Posição inválida na fila.")
        else:
            await self.bot.on_tree_error(interaction, error)

    async def cog_app_command_error(self, interaction, error):
        await self.interaction_error(interaction, error)

    async def suggestions(self, interaction: discord.Interaction, current: str):
        tracks = await self.autocomplete.search(current, interaction.user.id)
        choices = []
        for track in tracks:
            url = f"https://youtu.be/{track.id}" if track.extractor == "youtube" else track.url
            if len(url) <= 100:
                label = (
                    f"{track.title} — {track.artist or 'Canal desconhecido'} "
                    f"({time_text(track.duration)})"
                )
                choices.append(app_commands.Choice(name=label[:100], value=url))
        return choices

    @app_commands.command(name="tocar", description="Busque uma música ou adicione uma playlist")
    @app_commands.autocomplete(busca=suggestions)
    async def play(self, interaction: discord.Interaction, busca: str):
        try:
            await self.voice_check(interaction)
        except ValueError as exc:
            await respond(interaction, str(exc))
            return
        await interaction.response.defer(thinking=True)
        await interaction.edit_original_response(embed=embed("Buscando…"))
        try:
            await self._play(interaction, busca)
        except (ValueError, MusicError) as exc:
            await interaction.edit_original_response(embed=embed(str(exc)))
        except Exception:
            log.exception("Falha ao adicionar música")
            await interaction.edit_original_response(
                embed=embed("Não consegui adicionar a música. Tente novamente.")
            )

    async def _play(self, interaction, busca):
        await self.voice_check(interaction)
        tracks = await self.container.music_resolver.resolve(busca, interaction.user.id)
        if not tracks:
            raise ValueError("Não encontrei faixas para adicionar.")
        existing = interaction.guild.voice_client
        voice = await self.voice_check(interaction, connect=True)
        self.channels[interaction.guild_id] = interaction.channel
        try:
            position = await self.player.enqueue(
                interaction.guild_id,
                tracks,
                self.container.create_audio_output(voice),
                bitrate=voice.channel.bitrate,
            )
        except BaseException:
            if existing is None:
                await voice.disconnect(force=True)
            raise
        self.panel.request(interaction.guild_id)
        await self.player.set_listeners(
            interaction.guild_id, sum(not m.bot for m in voice.channel.members)
        )
        message = (
            (
                f"Adicionada: {tracks[0].title[:200]} — "
                + (f"posição {position} na fila." if position else "tocando agora.")
            )
            if len(tracks) == 1
            else f"Adicionadas {len(tracks)} faixas."
        )
        if tracks.skipped:
            message += f" Itens pulados: {tracks.skipped}."
        await interaction.edit_original_response(embed=embed(message))

    @app_commands.command(name="pular", description="Pule a faixa atual")
    async def skip(self, interaction: discord.Interaction):
        await self.ready(interaction)
        await self.player.skip(interaction.guild_id)
        await respond(interaction, "Faixa pulada.")

    @app_commands.command(name="voltar", description="Volte à faixa anterior")
    async def previous(self, interaction: discord.Interaction):
        await self.ready(interaction)
        await self.player.previous(interaction.guild_id)
        await respond(interaction, "Voltando à faixa anterior, se disponível.")

    @app_commands.command(name="pausar", description="Pause a reprodução")
    async def pause(self, interaction: discord.Interaction):
        await self.ready(interaction)
        await self.player.pause(interaction.guild_id)
        await respond(interaction, "Reprodução pausada.")

    @app_commands.command(name="continuar", description="Continue a reprodução")
    async def resume(self, interaction: discord.Interaction):
        await self.ready(interaction)
        await self.player.resume(interaction.guild_id)
        await respond(interaction, "Reprodução retomada.")

    @app_commands.command(name="parar", description="Pare a música e saia do canal")
    async def stop(self, interaction: discord.Interaction):
        await self.ready(interaction)
        await self.stop_with_confirmation(
            interaction, await self.player.snapshot(interaction.guild_id)
        )

    async def stop_with_confirmation(self, interaction, snapshot):
        async def action(confirmation):
            await self.ready(confirmation)
            await self.player.stop(confirmation.guild_id)
            await respond(confirmation, "Reprodução encerrada.")

        if len(snapshot.queue) + bool(snapshot.current) <= 1:
            await action(interaction)
            return
        view = Confirm(interaction.user.id, action)
        if interaction.response.is_done():
            view.message = await interaction.followup.send(
                embed=embed("Parar a música e sair do canal?"), view=view, ephemeral=True, wait=True
            )
        else:
            await interaction.response.send_message(
                embed=embed("Parar a música e sair do canal?"), view=view, ephemeral=True
            )
            view.message = await interaction.original_response()

    @app_commands.command(name="fila", description="Veja a fila de músicas")
    async def queue(self, interaction: discord.Interaction):
        await self.ready(interaction)
        snapshot = await self.player.snapshot(interaction.guild_id)
        if snapshot is None:
            raise ValueError("Não há música em reprodução neste servidor.")
        view = QueueView(snapshot.queue, interaction.user.id)
        await interaction.response.send_message(embed=view.page_embed(), view=view, ephemeral=True)

    @app_commands.command(name="tocando", description="Veja a faixa atual")
    async def now_playing(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        await self.ready(interaction)
        snapshot = await self.player.snapshot(interaction.guild_id)
        message = await self.panel.refresh(interaction.guild_id, preserve=True)
        if not message:
            await respond(
                interaction,
                "Não consegui atualizar ou criar o painel. Verifique minhas permissões no canal.",
            )
            return
        title = (
            discord.utils.escape_markdown(snapshot.current.title[:200])
            if snapshot.current
            else "Nenhuma faixa no momento"
        )
        await respond(interaction, f"Faixa atual: **{title}**. [Abrir painel]({message.jump_url})")

    @app_commands.command(name="volume", description="Ajuste o volume")
    async def volume(
        self, interaction: discord.Interaction, valor: app_commands.Range[int, 0, 100]
    ):
        await self.ready(interaction)
        await self.player.set_volume(interaction.guild_id, valor)
        await respond(interaction, f"Volume: {valor}%.")

    @app_commands.command(name="loop", description="Escolha o modo de repetição")
    @app_commands.choices(
        modo=[app_commands.Choice(name=x, value=x) for x in ("desligado", "faixa", "fila")]
    )
    async def loop(self, interaction: discord.Interaction, modo: app_commands.Choice[str]):
        await self.ready(interaction)
        await self.player.set_loop(interaction.guild_id, modo.value)
        await respond(interaction, f"Repetição: {modo.value}.")

    @app_commands.command(name="radio", description="Veja ou altere o modo rádio")
    @app_commands.choices(
        modo=[app_commands.Choice(name=x, value=x) for x in ("ligar", "desligar")]
    )
    async def radio(
        self, interaction: discord.Interaction, modo: app_commands.Choice[str] | None = None
    ):
        snapshot = await self.player.snapshot(interaction.guild_id)
        enabled = await self.player.get_radio_enabled(interaction.guild_id)
        if modo is not None:
            if snapshot:
                await self.voice_check(interaction)
            enabled = modo.value == "ligar"
            await self.player.set_radio_enabled(interaction.guild_id, enabled)
        message = f"Rádio {'ligado' if enabled else 'desligado'}."
        if modo is None:
            message += " O rádio sugere músicas após os pedidos, usando uma semente do YouTube."
        if enabled and snapshot and snapshot.loop != LoopMode.OFF:
            message += " O loop tem prioridade."
        await respond(interaction, message)

    @app_commands.command(name="embaralhar", description="Embaralhe a fila")
    async def shuffle(self, interaction: discord.Interaction):
        await self.ready(interaction)
        await self.player.shuffle(interaction.guild_id)
        await respond(interaction, "Fila embaralhada.")

    @app_commands.command(name="remover", description="Remova uma posição da fila")
    async def remove(
        self, interaction: discord.Interaction, posicao: app_commands.Range[int, 1, 500]
    ):
        await self.ready(interaction)
        track = await self.player.remove(interaction.guild_id, posicao - 1)
        await respond(interaction, f"Removida: {track.title[:200]}.")

    @app_commands.command(name="mover", description="Mova uma faixa na fila")
    async def move(
        self,
        interaction: discord.Interaction,
        origem: app_commands.Range[int, 1, 500],
        destino: app_commands.Range[int, 1, 500],
    ):
        await self.ready(interaction)
        await self.player.move(interaction.guild_id, origem - 1, destino - 1)
        await respond(interaction, "Faixa movida.")

    @app_commands.command(name="limpar", description="Limpe as próximas faixas da fila")
    async def clear(self, interaction: discord.Interaction):
        await self.ready(interaction)

        async def action(button_interaction):
            await self.ready(button_interaction)
            await self.player.clear(button_interaction.guild_id)
            await respond(button_interaction, "Fila limpa.")

        view = Confirm(interaction.user.id, action)
        await interaction.response.send_message(
            embed=embed("Limpar as próximas faixas?"),
            view=view,
            ephemeral=True,
        )
        view.message = await interaction.original_response()

    @app_commands.command(name="avancar", description="Vá para uma posição da faixa")
    async def seek(self, interaction: discord.Interaction, tempo: str):
        await self.ready(interaction)
        await self.player.seek(interaction.guild_id, parse_position(tempo))
        await respond(interaction, "Posição atualizada.")

    @app_commands.command(name="cache", description="Veja e limpe o cache de música")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def cache(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        stats = await self.container.music_cache.stats()

        async def action(button_interaction):
            if not button_interaction.permissions.manage_guild:
                return await respond(button_interaction, "Você precisa gerenciar o servidor.")
            await self.container.music_cache.clear()
            await respond(button_interaction, "Cache limpo; faixas em uso foram preservadas.")

        message = (
            f"Faixas: {stats['tracks']}\nTamanho: {stats['bytes'] / 1024**2:.1f} MiB\n"
            f"Espaço livre: {stats['free_bytes'] / 1024**3:.1f} GiB\nLimpar o cache?"
        )
        view = Confirm(interaction.user.id, action)
        view.message = await interaction.followup.send(
            embed=embed(message), view=view, ephemeral=True, wait=True
        )

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        guild = member.guild
        voice = guild.voice_client
        if member.id == self.bot.user.id and before.channel != after.channel:
            if before.channel is not None and after.channel is None:
                await self.player.disconnect(guild.id)
            elif after.channel is not None:
                await self.player.set_listeners(
                    guild.id, sum(not m.bot for m in after.channel.members)
                )
            return
        if (
            voice
            and voice.channel
            and (before.channel == voice.channel or after.channel == voice.channel)
        ) and await self.player.snapshot(guild.id):
            await self.player.set_listeners(guild.id, sum(not m.bot for m in voice.channel.members))

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        voice = channel.guild.voice_client
        if voice and voice.channel == channel:
            await self.player.disconnect(channel.guild.id)


async def setup(bot, container):
    cog = Music(bot, container)
    bot.add_view(PanelView(cog))
    cog.panel.start_restore()
    for command in cog.get_app_commands():
        app_commands.guild_only()(command)
    await bot.add_cog(cog)
