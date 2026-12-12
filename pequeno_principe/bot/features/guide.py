import logging
import time
from collections import OrderedDict

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.guide_content import build_guide
from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.guide import GuideError, index_page

log = logging.getLogger(__name__)


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class Guide(commands.GroupCog, group_name="guia", group_description="Guia dos comandos do bot"):
    def __init__(self, bot, container):
        self.bot = bot
        self.container = container
        self.command_ids = OrderedDict()

    async def pages(self, guild):
        date = self.container.clock.now().astimezone(self.container.settings.timezone)
        ids = await self.fetch_ids(guild)
        return build_guide(self.bot.tree, f"Atualizado em {date:%d/%m/%Y}", ids)

    async def fetch_ids(self, guild):
        cached = self.command_ids.get(guild.id)
        if cached and cached[0] > time.monotonic():
            self.command_ids.move_to_end(guild.id)
            return cached[1]
        ids = {}
        for target in (None, guild):
            try:
                commands = await self.bot.tree.fetch_commands(guild=target)
            except discord.HTTPException, OSError:
                continue
            ids.update(
                {
                    c.name: c.id
                    for c in commands
                    if c.type == discord.AppCommandType.chat_input and c.id
                }
            )
        if not ids:
            return ids
        self.command_ids[guild.id] = (time.monotonic() + 3600, ids)
        self.command_ids.move_to_end(guild.id)
        while len(self.command_ids) > 128:
            self.command_ids.popitem(last=False)
        return ids

    @app_commands.command(name="previa", description="Veja o guia sem publicá-lo")
    @app_commands.checks.has_permissions(administrator=True)
    async def preview(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        pages = await self.pages(interaction.guild)
        items = [index_page(pages), *(e for page in pages for e in page.embeds)]
        group = []
        size = 0
        for item in items:
            if group and (len(group) == 10 or size + item.size > 6000):
                await interaction.followup.send(
                    embeds=group, ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
                )
                group, size = [], 0
            rendered = embed(
                item.description, title=item.title, color=item.color, footer=item.footer
            )
            for field in item.fields:
                rendered.add_field(name=field.name, value=field.value, inline=field.inline)
            group.append(rendered)
            size += item.size
        if group:
            await interaction.followup.send(
                embeds=group, ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
            )

    @app_commands.command(name="publicar", description="Publique ou atualize o guia do bot")
    @app_commands.checks.has_permissions(administrator=True)
    async def publish(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            channel_id = await self.container.guide.publish(
                interaction.guild_id,
                self.container.create_guide_transport(interaction.guild),
                await self.pages(interaction.guild),
            )
        except GuideError as exc:
            await respond(interaction, str(exc))
        except discord.Forbidden:
            log.exception("Falha inesperada ao publicar guia guild_id=%s", interaction.guild_id)
            await respond(
                interaction,
                "Não consegui publicar o guia. Confira as permissões do meu cargo e do canal.",
            )
        except discord.HTTPException:
            log.exception("Falha inesperada ao publicar guia guild_id=%s", interaction.guild_id)
            await respond(
                interaction,
                "O Discord não conseguiu atualizar o guia agora. Tente novamente em instantes.",
            )
        else:
            await respond(interaction, f"Guia publicado em <#{channel_id}>!")


async def setup(bot, container):
    await bot.add_cog(Guide(bot, container))
