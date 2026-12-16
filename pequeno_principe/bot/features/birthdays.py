import logging
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.channels import resolve_posting_channel
from pequeno_principe.bot.community_cards import birthday_card
from pequeno_principe.bot.responses import embed, render_card, respond
from pequeno_principe.domain.guild_settings import ChannelKind
from pequeno_principe.services.birthdays import GIFT
from pequeno_principe.services.scheduler import Scheduler

logger = logging.getLogger(__name__)


class RemoveConfirmation(discord.ui.View):
    def __init__(self, cog, user_id):
        super().__init__(timeout=60)
        self.cog = cog
        self.user_id = user_id

    @discord.ui.button(label="Confirmar remoção", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            return await respond(interaction, "Essa confirmação pertence a outra pessoa.")
        await interaction.response.defer(ephemeral=True)
        removed = await self.cog.service.remove_birthday(interaction.guild_id, self.user_id)
        self.cog.scheduler.wake()
        self.stop()
        await interaction.edit_original_response(view=None)
        await respond(
            interaction,
            "Aniversário removido!" if removed else "Você ainda não cadastrou uma data.",
        )


@app_commands.guild_only()
class Birthdays(
    commands.GroupCog, group_name="aniversario", group_description="Celebre aniversários"
):
    def __init__(self, bot, container):
        self.bot = bot
        self.container = container
        self.service = container.birthdays
        self.scheduler = Scheduler(
            container.clock, self.next_due, self.announce, retry_seconds=1800
        )
        self.retry_at = None
        self.task = None

    @commands.Cog.listener()
    async def on_ready(self):
        if self.task is None or self.task.done():
            import asyncio

            self.task = asyncio.create_task(self.scheduler.run())

    async def cog_unload(self):
        if self.task:
            self.task.cancel()
            import asyncio
            import contextlib

            with contextlib.suppress(asyncio.CancelledError):
                await self.task

    async def next_due(self):
        now = self.container.clock.now()
        morning = self.service.next_morning()
        if now < morning:
            return morning
        for guild in self.bot.guilds:
            for birthday in await self.service.pending(guild.id):
                if await self.is_member(guild, birthday.user_id):
                    return min(
                        max(now, self.retry_at or now), self.service.next_morning(tomorrow=True)
                    )
        return self.service.next_morning(tomorrow=True)

    @staticmethod
    async def is_member(guild, user_id):
        if guild.get_member(user_id) is not None:
            return True
        try:
            await guild.fetch_member(user_id)
        except discord.NotFound:
            return False
        return True

    async def announce(self):
        missing_channel = False
        for guild in self.bot.guilds:
            pending = [
                birthday
                for birthday in await self.service.pending(guild.id)
                if await self.is_member(guild, birthday.user_id)
            ]
            if not pending:
                continue
            channel = await resolve_posting_channel(
                guild, self.container.guild_settings, ChannelKind.ANNOUNCEMENTS
            )
            if channel is None:
                missing_channel = True
                logger.warning("Canal de anúncios indisponível no servidor %s", guild.id)
                continue
            year = self.container.clock.now().astimezone(self.service.timezone).year
            for birthday in pending:
                member = guild.get_member(birthday.user_id)
                if member is None:
                    try:
                        member = await guild.fetch_member(birthday.user_id)
                    except discord.NotFound:
                        continue
                if member is None:
                    continue
                if await self.service.award_birthday_gift(birthday, year, GIFT):
                    try:
                        await channel.send(
                            content="@everyone",
                            embed=render_card(
                                birthday_card(
                                    member.display_name,
                                    str(member.display_avatar.url)
                                    if member.display_avatar
                                    else None,
                                    GIFT,
                                    self.container.clock.now(),
                                )
                            ),
                            allowed_mentions=discord.AllowedMentions(
                                everyone=True, users=False, roles=False, replied_user=False
                            ),
                        )
                    except discord.HTTPException:
                        logger.exception("Falha ao anunciar aniversário no servidor %s", guild.id)
        self.retry_at = (
            self.container.clock.now() + timedelta(minutes=30) if missing_channel else None
        )

    @app_commands.command(name="definir", description="Cadastre uma data de aniversário")
    async def define(
        self,
        interaction: discord.Interaction,
        dia: int,
        mes: int,
        usuario: discord.Member | None = None,
    ):
        member = usuario or interaction.user
        if member.id != interaction.user.id and not interaction.permissions.manage_guild:
            return await respond(
                interaction, "Para cadastrar outra pessoa, você precisa de Gerenciar servidor."
            )
        await interaction.response.defer(ephemeral=True)
        try:
            await self.service.set(interaction.guild_id, member.id, dia, mes)
        except ValueError:
            return await respond(interaction, "Essa data não existe. Confira o dia e o mês!")
        self.scheduler.wake()
        await respond(
            interaction, f"Aniversário de <@{member.id}> salvo para **{dia:02d}/{mes:02d}**! 🎂"
        )

    @app_commands.command(name="remover", description="Remova seu aniversário")
    async def remove(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            embed=embed("Quer mesmo remover seu aniversário?"),
            view=RemoveConfirmation(self, interaction.user.id),
            ephemeral=True,
        )

    async def show(self, interaction, upcoming):
        await interaction.response.defer(ephemeral=True)
        entries = await self.service.upcoming(interaction.guild_id)
        if not upcoming:
            entries.sort(key=lambda item: (item[1].month, item[1].day, item[1].user_id))
        lines = [f"**{b.day:02d}/{b.month:02d}** — <@{b.user_id}>" for _, b in entries[:30]]
        if len(entries) > 30:
            lines.append(f"E mais {len(entries) - 30} pessoas.")
        await respond(
            interaction,
            "\n".join(lines) or "Ainda não há aniversários cadastrados.",
            title="Próximos aniversários 🎂" if upcoming else "Aniversários 🎂",
        )

    @app_commands.command(name="lista", description="Veja os aniversários cadastrados")
    async def list_birthdays(self, interaction: discord.Interaction):
        await self.show(interaction, False)

    @app_commands.command(name="proximos", description="Veja os próximos aniversários")
    async def next_birthdays(self, interaction: discord.Interaction):
        await self.show(interaction, True)


async def setup(bot, container):
    await bot.add_cog(Birthdays(bot, container))
