import logging

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.guide_content import build_guide
from pequeno_principe.bot.responses import respond
from pequeno_principe.domain.guide import GuideError

log = logging.getLogger(__name__)


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class Guide(commands.GroupCog, group_name="guia", group_description="Guia dos comandos do bot"):
    def __init__(self, bot, container):
        self.bot = bot
        self.container = container

    @app_commands.command(name="publicar", description="Publique ou atualize o guia do bot")
    @app_commands.checks.has_permissions(administrator=True)
    async def publish(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            channel_id = await self.container.guide.publish(
                interaction.guild_id,
                self.container.create_guide_transport(interaction.guild),
                build_guide(self.bot.tree),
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
