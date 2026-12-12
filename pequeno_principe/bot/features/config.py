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

    @app_commands.command(name="jogos", description="Configure os canais de jogos")
    @app_commands.checks.has_permissions(administrator=True)
    async def games(
        self,
        interaction: discord.Interaction,
        conquistas: discord.TextChannel | None = None,
        tft: discord.TextChannel | None = None,
    ):
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        repository = self.container.game_stats_repository
        try:
            category = discord.utils.get(guild.categories, name="🎮 Jogos")
            channels = []
            for key, supplied, name in (
                ("achievements", conquistas, "🏆・conquistas"),
                ("tft", tft, "♟️・tft"),
            ):
                channel = supplied
                if channel is None:
                    saved = await repository.get_channel(guild.id, key)
                    channel = guild.get_channel(saved) if saved else None
                if channel is None:
                    if category is None:
                        category = await guild.create_category("🎮 Jogos")
                    channel = discord.utils.get(category.text_channels, name=name)
                    if channel is None:
                        channel = await guild.create_text_channel(name, category=category)
                channels.append((key, channel))
            for key, channel in channels:
                await repository.set_channel(guild.id, key, channel.id)
        except discord.Forbidden:
            await respond(
                interaction,
                "Não consegui configurar os canais. Confira minhas permissões "
                "para gerenciar canais.",
            )
        except discord.HTTPException:
            await respond(
                interaction, "O Discord não conseguiu configurar os canais agora. Tente novamente."
            )
        else:
            await respond(
                interaction,
                f"Canais configurados: <#{channels[0][1].id}> e <#{channels[1][1].id}>.",
            )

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
