import asyncio
import contextlib
import logging
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.channels import resolve_posting_channel
from pequeno_principe.bot.community_cards import reminder_card, welcome_card
from pequeno_principe.bot.responses import embed, render_card, respond
from pequeno_principe.domain.guild_settings import ChannelKind
from pequeno_principe.services.scheduler import Scheduler

logger = logging.getLogger(__name__)
WELCOME_MESSAGES = (
    "Chegou <@{id}>! Esconde o bolo, ou melhor, divide com a visita! 🎂",
    "<@{id}> entrou! O comitê de boas-vindas estava treinando a dancinha. 💃",
    "Olha quem pousou no planeta: <@{id}>! Puxa uma cadeira e fica à vontade. 🌟",
    "Bem-vindo(a), <@{id}>! A bagunça é organizada, prometemos... mais ou menos. ✨",
)


class CancelConfirmation(discord.ui.View):
    def __init__(self, cog, reminder):
        super().__init__(timeout=60)
        self.cog, self.reminder = cog, reminder

    @discord.ui.button(label="Sim, cancelar", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.reminder.user_id:
            return await respond(interaction, "Essa confirmação pertence a outra pessoa.")
        await interaction.response.defer(ephemeral=True)
        removed = await self.cog.service.cancel_reminder(
            interaction.guild_id, interaction.user.id, self.reminder.id
        )
        self.cog.scheduler.wake()
        self.stop()
        await interaction.edit_original_response(view=None)
        await respond(
            interaction,
            "Lembrete cancelado!" if removed else "Esse lembrete já saiu ou foi cancelado.",
        )


class Reminders(commands.Cog):
    reminder_group = app_commands.Group(
        name="lembrete", description="Cuide dos seus lembretes", guild_only=True
    )

    def __init__(self, bot, container):
        self.bot, self.container = bot, container
        self.service = container.reminders
        self.guide = container.guide
        self.scheduler = Scheduler(container.clock, self.next_due, self.run_due)
        self.task = None

    @commands.Cog.listener()
    async def on_ready(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.scheduler.run())

    async def cog_unload(self):
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.task

    async def next_due(self):
        return await self.service.next_due_reminder()

    async def run_due(self):
        for item in await self.service.due_reminders(self.container.clock.now()):
            mentions = discord.AllowedMentions(
                everyone=False,
                roles=False,
                users=[discord.Object(id=item.user_id)],
                replied_user=False,
            )
            try:
                user = self.bot.get_user(item.user_id) or await self.bot.fetch_user(item.user_id)
                await user.send(
                    embed=render_card(reminder_card(item.text, self.container.clock.now())),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException as dm_error:
                try:
                    if not isinstance(dm_error, discord.Forbidden):
                        raise dm_error
                    channel = self.bot.get_channel(item.channel_id) or await self.bot.fetch_channel(
                        item.channel_id
                    )
                    if getattr(getattr(channel, "guild", None), "id", None) != item.guild_id:
                        raise ValueError("Canal pertence a outro servidor")
                    await channel.send(
                        f"<@{item.user_id}> Não consegui enviar sua mensagem privada.",
                        embed=render_card(reminder_card(item.text, self.container.clock.now())),
                        allowed_mentions=mentions,
                    )
                except (discord.HTTPException, ValueError, AttributeError) as channel_error:
                    permanent = (discord.Forbidden, discord.NotFound, ValueError, AttributeError)
                    if isinstance(channel_error, permanent) and isinstance(
                        dm_error, (discord.Forbidden, discord.NotFound)
                    ):
                        await self.service.cancel_reminder(item.guild_id, item.user_id, item.id)
                        logger.warning("Lembrete %s removido: entrega impossível", item.id)
                    else:
                        removed = await self.service.retry_reminder(
                            item.guild_id,
                            item.id,
                            self.container.clock.now() + timedelta(minutes=5),
                            5,
                        )
                        logger.warning(
                            "Falha temporária no lembrete %s; removido=%s", item.id, removed
                        )
                    continue
            await self.service.cancel_reminder(item.guild_id, item.user_id, item.id)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.bot:
            return
        channel = await resolve_posting_channel(
            member.guild, self.container.guild_settings, ChannelKind.WELCOME
        )
        if channel:
            try:
                guide = self.bot.get_cog("Guide")
                ids = await guide.fetch_ids(member.guild) if guide else {}
                help_command = f"</ajuda:{ids['ajuda']}>" if ids.get("ajuda") else "/ajuda"
                guide_channel = await self.guide.published_channel(member.guild.id)
                content = self.container.random.choice(WELCOME_MESSAGES).format(id=member.id)
                card = None
                if channel.permissions_for(member.guild.me).embed_links:
                    card = render_card(
                        welcome_card(
                            member.display_name,
                            str(member.display_avatar.url) if member.display_avatar else None,
                            help_command,
                            guide_channel,
                            self.container.clock.now(),
                        )
                    )
                else:
                    hint = f"Conheça o bot com {help_command}"
                    if guide_channel:
                        hint += f" ou veja o guia em <#{guide_channel}>"
                    content += f"\n{hint}."
                await channel.send(
                    content,
                    embed=card,
                    allowed_mentions=discord.AllowedMentions(
                        everyone=False,
                        roles=False,
                        users=[discord.Object(id=member.id)],
                        replied_user=False,
                    ),
                )
            except discord.HTTPException:
                logger.warning("Não foi possível dar boas-vindas no servidor %s", member.guild.id)

    @reminder_group.command(name="cancelar", description="Cancele um dos seus lembretes")
    async def cancel(self, interaction: discord.Interaction, lembrete: str):
        await interaction.response.defer(ephemeral=True)
        items = await self.service.list_reminders(interaction.guild_id, interaction.user.id)
        item = next((item for item in items if str(item.id) == lembrete), None)
        if not item:
            return await respond(interaction, "Não achei esse lembrete entre os seus.")
        await interaction.followup.send(
            embed=embed(f"Cancelar o lembrete para <t:{int(item.due_at.timestamp())}:R>?"),
            view=CancelConfirmation(self, item),
            ephemeral=True,
        )

    @cancel.autocomplete("lembrete")
    async def cancel_autocomplete(self, interaction: discord.Interaction, current: str):
        items = await self.service.list_reminders(interaction.guild_id, interaction.user.id)
        return [
            app_commands.Choice(name=item.text[:100], value=str(item.id))
            for item in items
            if current.casefold() in item.text.casefold()
        ][:25]

    @app_commands.command(name="lembrar", description="Receba um lembrete por mensagem privada")
    @app_commands.guild_only()
    async def remember(self, interaction: discord.Interaction, tempo: str, texto: str):
        await interaction.response.defer(ephemeral=True)
        try:
            item = await self.service.create(
                interaction.guild_id, interaction.channel_id, interaction.user.id, tempo, texto
            )
        except ValueError as error:
            return await respond(interaction, str(error))
        self.scheduler.wake()
        await respond(
            interaction,
            f"Vou te lembrar por mensagem privada <t:{int(item.due_at.timestamp())}:R>.",
        )

    @app_commands.command(name="lembretes", description="Veja seus lembretes deste servidor")
    @app_commands.guild_only()
    async def list_reminders(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        items = await self.service.list_reminders(interaction.guild_id, interaction.user.id)
        lines = [
            f"<t:{int(item.due_at.timestamp())}:R> — "
            f"{discord.utils.escape_markdown(item.text[:150])}"
            for item in items
        ]
        await respond(
            interaction,
            "\n".join(lines) or "Você ainda não tem lembretes por aqui.",
            title="Seus lembretes ⏰",
        )


async def setup(bot, container):
    await bot.add_cog(Reminders(bot, container))
