import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta

import discord
from discord import app_commands
from discord.ext import commands, tasks

from pequeno_principe.bot.economy_presenter import daily_card, profile_card
from pequeno_principe.bot.responses import respond, respond_card
from pequeno_principe.domain.economy import (
    MESSAGE_COOLDOWN_SECONDS,
    MessageReward,
    VoiceReward,
    daily_reward,
)
from pequeno_principe.domain.rewards import DAILY_CAP, RULES
from pequeno_principe.domain.wallet import InsufficientFunds

logger = logging.getLogger(__name__)


def earning_summary():
    return (
        "**Como ganhar moedas**\n"
        f"💬 {MessageReward().calculate(1).coins} por mensagem "
        f"(uma a cada {MESSAGE_COOLDOWN_SECONDS}s)\n"
        f"🎙️ {VoiceReward().calculate(1).coins} por minuto em call com 2+ pessoas, "
        "sem estar mutado ou ensurdecido e fora do canal AFK\n"
        f"📅 /daily: {daily_reward(1)} moedas e bônus por sequência\n"
        "🎮 Vitórias em jogos rendem moedas; o prêmio varia conforme o jogo.\n"
        f"🏆 Conquistas Xbox/Steam: raras {RULES['rare']}, lendárias {RULES['legendary']}, "
        f"100% {RULES['completion']}; marco Xbox {RULES['milestone']}.\n"
        f"🎮 LoL/TFT: divisão {RULES['division']}, tier {RULES['tier']}; "
        f"pentakill {RULES['pentakill']}, desafio {RULES['challenge']}, "
        f"1º lugar TFT {RULES['win']}.\n"
        f"Limite de conquistas: {DAILY_CAP} moedas por dia."
    )


class Economy(commands.Cog):
    def __init__(self, bot, container):
        self.bot, self.service, self.wallet = bot, container.economy, container.wallet
        self.rewards = getattr(container, "rewards", None)
        self.sessions = {}
        self.voice_lock = asyncio.Lock()
        self.connected = False
        self.flush_loop.start()

    async def cog_unload(self):
        task = self.flush_loop.get_task()
        self.flush_loop.cancel()
        if task:
            await asyncio.gather(task, return_exceptions=True)
        async with self.voice_lock:
            await self.checkpoint(datetime.now(UTC))
            self.sessions.clear()
            await self.service.flush()

    async def checkpoint(self, now, guild_id=None):
        for key, (started, eligible, channel_id) in list(self.sessions.items()):
            if guild_id is not None and key[0] != guild_id:
                continue
            seconds = int((now - started).total_seconds())
            if seconds > 0:
                end = started + timedelta(seconds=seconds)
                await self.service.voice(*key, started, end, eligible)
                self.sessions[key] = (end, eligible, channel_id)

    def refresh(self, guild, now):
        old = {key: value for key, value in self.sessions.items() if key[0] == guild.id}
        for key in old:
            del self.sessions[key]
        for channel in guild.voice_channels + guild.stage_channels:
            humans = [member for member in channel.members if not member.bot]
            for member in humans:
                if len(self.sessions) >= 10000:
                    return
                state = member.voice
                eligible = (
                    len(humans) > 1
                    and channel != guild.afk_channel
                    and state
                    and not (state.mute or state.deaf or state.self_mute or state.self_deaf)
                )
                key = (guild.id, member.id)
                previous = old.get(key)
                started = (
                    previous[0]
                    if previous and previous[1:] == (bool(eligible), channel.id)
                    else now
                )
                self.sessions[key] = (started, bool(eligible), channel.id)

    @commands.Cog.listener()
    async def on_ready(self):
        async with self.voice_lock:
            if not self.connected:
                self.connected = True
                now = datetime.now(UTC)
                for guild in self.bot.guilds:
                    self.refresh(guild, now)

    @commands.Cog.listener()
    async def on_disconnect(self):
        async with self.voice_lock:
            if self.connected:
                try:
                    await self.checkpoint(datetime.now(UTC))
                except Exception:
                    logger.exception("Falha ao registrar sessões de voz na desconexão")
                    return
                self.sessions.clear()
                self.connected = False
                try:
                    await self.service.flush()
                except Exception:
                    logger.exception("Falha ao gravar economia na desconexão")

    @commands.Cog.listener()
    async def on_resumed(self):
        await self.on_ready()

    @commands.Cog.listener()
    async def on_guild_join(self, guild):
        async with self.voice_lock:
            if self.connected:
                self.refresh(guild, datetime.now(UTC))

    @commands.Cog.listener()
    async def on_guild_remove(self, guild):
        async with self.voice_lock:
            try:
                await self.checkpoint(datetime.now(UTC), guild.id)
            except Exception:
                logger.exception("Falha ao registrar sessões de voz ao sair do servidor")
                return
            self.sessions = {
                key: value for key, value in self.sessions.items() if key[0] != guild.id
            }

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if not self.connected:
            return
        async with self.voice_lock:
            now = datetime.now(UTC)
            try:
                await self.checkpoint(now, member.guild.id)
            except Exception:
                logger.exception("Falha ao registrar sessões de voz")
                return
            self.refresh(member.guild, now)

    @tasks.loop(seconds=60)
    async def flush_loop(self):
        try:
            await self.flush_and_notify(datetime.now(UTC))
        except Exception:
            logger.exception(
                "Falha no processamento periódico da economia; nova tentativa em breve"
            )
            return

    async def flush_and_notify(self, now, guild_id=None):
        async with self.voice_lock:
            if self.connected:
                await self.checkpoint(now, guild_id)
            ups = await self.service.flush()
        for guild_id, user_id, new_level in ups:
            guild = self.bot.get_guild(guild_id)
            member = guild.get_member(user_id) if guild else None
            if member:
                with contextlib.suppress(discord.HTTPException):
                    await member.send(
                        f"Você chegou ao nível **{new_level}** em {guild.name}! 🌟",
                        allowed_mentions=discord.AllowedMentions.none(),
                    )

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.guild and not message.author.bot:
            try:
                ups = await self.service.message(
                    message.guild.id, message.author.id, datetime.now(UTC)
                )
            except Exception:
                logger.exception("Falha ao registrar mensagem na economia")
                return
            for guild, user, _new_level in ups:
                if guild == message.guild.id and user == message.author.id:
                    with contextlib.suppress(discord.HTTPException):
                        await message.add_reaction("🌟")

    @app_commands.command(name="daily", description="Pegue moedas com bônus de sequência")
    @app_commands.guild_only()
    async def daily(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        claimed, streak, amount = await self.service.daily(
            interaction.guild_id, interaction.user.id, datetime.now(UTC)
        )
        member = interaction.user
        avatar = getattr(member, "display_avatar", None)
        await respond_card(
            interaction,
            daily_card(
                member.display_name,
                str(avatar.url) if avatar else None,
                claimed,
                streak,
                amount,
                datetime.now(UTC),
            ),
        )

    @app_commands.command(name="saldo", description="Veja quantas moedas alguém tem")
    @app_commands.guild_only()
    async def balance(
        self, interaction: discord.Interaction, usuario: discord.Member | None = None
    ):
        await interaction.response.defer(ephemeral=True, thinking=True)
        member = usuario or interaction.user
        balance = await self.wallet.balance(interaction.guild_id, member.id)
        await respond(
            interaction,
            f"**{discord.utils.escape_markdown(member.display_name)}** "
            f"tem **{balance} moedas**. 🪙\n\n{earning_summary()}",
            title="Carteira",
        )

    @app_commands.command(name="extrato", description="Veja suas últimas movimentações")
    @app_commands.guild_only()
    async def statement(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        entries = await self.rewards.history(interaction.guild_id, interaction.user.id, 15)
        lines = [
            f"{entry.created_at.astimezone(self.rewards.timezone):%d/%m/%Y %H:%M} · "
            f"**{entry.amount:+} 🪙** · {discord.utils.escape_markdown(entry.reason[:100])}"
            for entry in entries
        ]
        await respond(
            interaction,
            ("\n".join(lines) or "Você ainda não tem movimentações.")[:4096],
            title="Extrato",
        )

    @app_commands.command(name="perfil", description="Veja o perfil de alguém")
    @app_commands.guild_only()
    async def profile(
        self, interaction: discord.Interaction, usuario: discord.Member | None = None
    ):
        await interaction.response.defer(ephemeral=True, thinking=True)
        member = usuario or interaction.user
        await self.service.flush()
        xp, streak = await self.service.get_profile(interaction.guild_id, member.id)
        balance = await self.wallet.balance(interaction.guild_id, member.id)
        avatar = getattr(member, "display_avatar", None)
        await respond_card(
            interaction,
            profile_card(
                member.display_name,
                str(avatar.url) if avatar else None,
                xp,
                balance,
                streak,
                datetime.now(UTC),
            ),
        )

    @app_commands.command(name="ranking", description="Veja quem está no topo")
    @app_commands.guild_only()
    @app_commands.choices(
        tipo=[
            app_commands.Choice(name="XP", value="xp"),
            app_commands.Choice(name="Moedas", value="moedas"),
            app_commands.Choice(name="XP desta semana", value="semana"),
        ]
    )
    async def ranking(self, interaction: discord.Interaction, tipo: app_commands.Choice[str]):
        await interaction.response.defer(ephemeral=True, thinking=True)
        await self.service.flush()
        rows = await self.service.ranking(interaction.guild_id, tipo.value, datetime.now(UTC))
        lines = []
        for index, (user_id, value) in enumerate(rows, 1):
            member = interaction.guild.get_member(user_id)
            name = (
                discord.utils.escape_markdown(member.display_name)
                if member
                else f"Usuário {user_id}"
            )
            lines.append(f"**{index}.** {name} — **{value}**")
        await respond(
            interaction,
            "\n".join(lines) or "Ainda não tem ninguém por aqui.",
            title=f"Ranking • {tipo.name}",
        )

    @app_commands.command(name="pix", description="Envie moedas para alguém")
    @app_commands.guild_only()
    async def pix(
        self,
        interaction: discord.Interaction,
        usuario: discord.Member,
        valor: app_commands.Range[int, 1],
    ):
        if usuario.bot or usuario.id == interaction.user.id:
            await respond(
                interaction, "Escolha outra pessoa que não seja bot para receber suas moedas."
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self.wallet.transfer(
                interaction.guild_id, interaction.user.id, usuario.id, valor, "Pix"
            )
        except InsufficientFunds:
            await respond(interaction, "Você não tem moedas suficientes para esse pix.")
            return
        await respond(
            interaction,
            f"Pix feito! **{valor} moedas** enviadas para "
            f"**{discord.utils.escape_markdown(usuario.display_name)}**. 🪙",
        )


async def setup(bot, container):
    await bot.add_cog(Economy(bot, container))
