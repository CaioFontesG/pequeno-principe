import asyncio
import contextlib
import logging
import re
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.services.scheduler import Scheduler

logger = logging.getLogger(__name__)


async def event_embed(service, event):
    timestamp = int(event.starts_at.timestamp())
    responses = await service.repository.responses(event.guild_id, event.id)
    lines = [event.description, f"<t:{timestamp}:F> • <t:{timestamp}:R>"]
    for key, label in [("vou", "Vou"), ("talvez", "Talvez"), ("nao", "Não")]:
        users = responses[key]
        shown = ", ".join(f"<@{user_id}>" for user_id in users[:20]) or "Ninguém ainda"
        if len(users) > 20:
            shown += f" e mais {len(users) - 20}"
        lines.append(f"**{label} ({len(users)}):** {shown}")
    return embed("\n\n".join(filter(None, lines)), title=event.name)


class EventButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"event:(?P<event_id>\d+):(?P<answer>vou|talvez|nao)",
):
    def __init__(self, event_id: int, answer: str, disabled: bool = False):
        labels = {
            "vou": ("Vou", discord.ButtonStyle.success),
            "talvez": ("Talvez", discord.ButtonStyle.secondary),
            "nao": ("Não", discord.ButtonStyle.danger),
        }
        label, style = labels[answer]
        super().__init__(
            discord.ui.Button(
                label=label, style=style, custom_id=f"event:{event_id}:{answer}", disabled=disabled
            )
        )
        self.event_id = event_id
        self.answer = answer

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match):
        return cls(int(match["event_id"]), match["answer"])

    async def callback(self, interaction):
        service = interaction.client.container.events
        await interaction.response.defer(ephemeral=True)
        if not interaction.guild_id or not await service.repository.respond(
            interaction.guild_id,
            self.event_id,
            interaction.user.id,
            self.answer,
            service.clock.now(),
        ):
            return await respond(interaction, "Esse evento já começou ou não está mais disponível.")
        event = await service.repository.get(interaction.guild_id, self.event_id)
        if event and interaction.message:
            await interaction.message.edit(
                embed=await event_embed(service, event), view=event_view(event)
            )
        await respond(interaction, "Sua resposta foi salva! ✨")


def event_view(event, disabled=False):
    view = discord.ui.View(timeout=None)
    for answer in ("vou", "talvez", "nao"):
        view.add_item(EventButton(event.id, answer, disabled=disabled))
    return view


class CancelConfirmation(discord.ui.View):
    def __init__(self, cog, event, user_id):
        super().__init__(timeout=60)
        self.cog, self.event, self.user_id = cog, event, user_id

    @discord.ui.button(label="Sim, cancelar", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        if interaction.user.id != self.user_id:
            return await respond(interaction, "Essa confirmação pertence a outra pessoa.")
        await interaction.response.defer(ephemeral=True)
        removed = await self.cog.service.repository.cancel(
            interaction.guild_id,
            self.event.id,
            interaction.user.id,
            interaction.permissions.manage_guild,
        )
        if removed:
            await self.cog.update_message(self.event, "Evento cancelado.")
            self.cog.scheduler.wake()
        self.stop()
        await interaction.edit_original_response(view=None)
        await respond(
            interaction,
            "Evento cancelado."
            if removed
            else "Não consegui cancelar. Confira suas permissões e se o evento está ativo.",
        )


@app_commands.guild_only()
class Events(
    commands.GroupCog, group_name="evento", group_description="Organize eventos com a galera"
):
    def __init__(self, bot, container):
        self.bot = bot
        self.service = container.events
        self.scheduler = Scheduler(container.clock, self.service.repository.next_due, self.run_due)
        self.task = None
        bot.add_dynamic_items(EventButton)

    @commands.Cog.listener()
    async def on_ready(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.scheduler.run())

    async def cog_unload(self):
        self.bot.remove_dynamic_items(EventButton)
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.task

    async def update_message(self, event, status=None):
        if not event.message_id:
            return
        try:
            channel = self.bot.get_channel(event.channel_id) or await self.bot.fetch_channel(
                event.channel_id
            )
            message = await channel.fetch_message(event.message_id)
            card = await event_embed(self.service, event)
            if status:
                card.description += f"\n\n**{status}**"
            await message.edit(
                embed=card,
                view=event_view(event, disabled=True),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.exception("Não foi possível atualizar o evento %s", event.id)

    async def run_due(self):
        now = self.service.clock.now()
        for event in await self.service.repository.due(now):
            if event.starts_at <= self.service.clock.now():
                await self.update_message(event, "O evento começou!")
                await self.service.repository.close(event.guild_id, event.id)
            else:
                batches = await self.service.repository.reminder_batches(event.guild_id, event.id)
                try:
                    if batches:
                        channel = self.bot.get_channel(
                            event.channel_id
                        ) or await self.bot.fetch_channel(event.channel_id)
                        for number, batch in batches[:1]:
                            current = await self.service.repository.get(event.guild_id, event.id)
                            if (
                                not current
                                or current.closed
                                or self.service.clock.now() >= event.starts_at
                            ):
                                break
                            await channel.send(
                                " ".join(f"<@{uid}>" for uid in batch),
                                embed=embed(
                                    f"**{discord.utils.escape_markdown(event.name)}** começa "
                                    f"<t:{int(event.starts_at.timestamp())}:R>!"
                                ),
                                allowed_mentions=discord.AllowedMentions(
                                    everyone=False,
                                    roles=False,
                                    users=[discord.Object(id=uid) for uid in batch],
                                    replied_user=False,
                                ),
                            )
                            await self.service.repository.mark_batch_delivered(
                                event.guild_id, event.id, number
                            )
                    await self.service.repository.mark_reminded(event.guild_id, event.id)
                except (discord.HTTPException, OSError) as error:
                    logger.exception("Não foi possível enviar o lembrete do evento %s", event.id)
                    await self.service.repository.defer_reminder(
                        event.guild_id,
                        event.id,
                        self.service.clock.now() + timedelta(seconds=60),
                        abandoned=isinstance(error, (discord.Forbidden, discord.NotFound)),
                    )

    @app_commands.command(name="criar", description="Crie um evento para o servidor")
    async def create(
        self, interaction: discord.Interaction, nome: str, quando: str, descricao: str = ""
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            event = await self.service.create(
                interaction.guild_id,
                interaction.channel_id,
                interaction.user.id,
                nome,
                quando,
                descricao,
            )
        except ValueError as error:
            return await respond(interaction, str(error))
        try:
            message = await interaction.channel.send(
                embed=await event_embed(self.service, event),
                view=event_view(event),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            await self.service.repository.set_message(event.guild_id, event.id, message.id)
        except discord.HTTPException:
            await self.service.repository.close(event.guild_id, event.id)
            return await respond(
                interaction,
                "Não consegui publicar o evento neste canal. Confira minhas permissões.",
            )
        self.scheduler.wake()
        await respond(interaction, f"Evento criado! [Veja a mensagem]({message.jump_url}).")

    @app_commands.command(name="lista", description="Veja os próximos eventos")
    async def list_events(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        events = await self.service.repository.list(interaction.guild_id)
        now = self.service.clock.now()
        lines = [
            f"**{discord.utils.escape_markdown(e.name)}** — <t:{int(e.starts_at.timestamp())}:F> "
            f"(<t:{int(e.starts_at.timestamp())}:R>)"
            for e in events
            if e.starts_at > now
        ][:25]
        await respond(
            interaction,
            "\n".join(lines) or "Ainda não há eventos por aqui.",
            title="Próximos eventos 📅",
        )

    @app_commands.command(name="cancelar", description="Cancele um evento criado por você")
    async def cancel(self, interaction: discord.Interaction, evento: str):
        await interaction.response.defer(ephemeral=True)
        event = (
            await self.service.repository.get(interaction.guild_id, int(evento))
            if evento.isdecimal()
            else None
        )
        if (
            not event
            or event.closed
            or event.starts_at <= self.service.clock.now()
            or (
                event.creator_id != interaction.user.id and not interaction.permissions.manage_guild
            )
        ):
            return await respond(
                interaction, "Evento não encontrado ou você não tem permissão para cancelá-lo."
            )
        await interaction.followup.send(
            embed=embed(f"Quer cancelar **{discord.utils.escape_markdown(event.name)}**?"),
            view=CancelConfirmation(self, event, interaction.user.id),
            ephemeral=True,
        )

    @cancel.autocomplete("evento")
    async def cancel_autocomplete(self, interaction: discord.Interaction, current: str):
        events = await self.service.repository.list(interaction.guild_id)
        return [
            app_commands.Choice(name=e.name[:100], value=str(e.id))
            for e in events
            if e.starts_at > self.service.clock.now()
            and (e.creator_id == interaction.user.id or interaction.permissions.manage_guild)
            and current.casefold() in e.name.casefold()
        ][:25]


async def setup(bot, container):
    await bot.add_cog(Events(bot, container))
