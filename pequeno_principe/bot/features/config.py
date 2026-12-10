import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import respond
from pequeno_principe.domain.guild_settings import ChannelKind


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class Config(
    commands.GroupCog, group_name="configurar", group_description="Configure este servidor"
):
    def __init__(self, container):
        self.container = container

    @app_commands.command(name="canal", description="Escolha um canal de postagem")
    @app_commands.choices(
        tipo=[
            app_commands.Choice(name="quotes", value=ChannelKind.QUOTES.value),
            app_commands.Choice(name="boas-vindas", value=ChannelKind.WELCOME.value),
            app_commands.Choice(name="anúncios", value=ChannelKind.ANNOUNCEMENTS.value),
        ]
    )
    async def channel(
        self,
        interaction: discord.Interaction,
        tipo: app_commands.Choice[str],
        canal: discord.TextChannel,
    ):
        await interaction.response.defer(ephemeral=True)
        await self.container.guild_settings.set_channel(
            interaction.guild_id, ChannelKind(tipo.value), canal.id
        )
        permissions = canal.permissions_for(interaction.guild.me)
        if not (permissions.view_channel and permissions.send_messages and permissions.embed_links):
            await respond(
                interaction,
                "Canal configurado, mas não consigo ver, enviar mensagens ou incorporar links "
                "nele. Confira minhas permissões.",
            )
        else:
            await respond(interaction, "Canal configurado!")

    @app_commands.command(name="ver", description="Veja as configurações do servidor")
    async def show(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        settings = await self.container.guild_settings.get(interaction.guild_id)

        def display(value):
            return f"<#{value}>" if value else "Não configurado"

        await respond(
            interaction,
            f"Quotes: {display(settings.quotes_channel_id)}\n"
            f"Boas-vindas: {display(settings.welcome_channel_id)}\n"
            f"Anúncios: {display(settings.announcements_channel_id)}",
        )


async def setup(bot, container):
    await bot.add_cog(Config(container))
