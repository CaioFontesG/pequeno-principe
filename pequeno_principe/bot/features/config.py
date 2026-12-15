import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.guide_content import permission_check
from pequeno_principe.bot.responses import respond
from pequeno_principe.domain.channel_names import choose_announcements_channel
from pequeno_principe.domain.guild_settings import ChannelKind


def channel_permission_warning(channel, member):
    permissions = channel.permissions_for(member)
    missing = [
        label
        for allowed, label in (
            (permissions.view_channel, "ver canal"),
            (permissions.send_messages, "enviar mensagens"),
            (permissions.embed_links, "incorporar links"),
        )
        if not allowed
    ]
    return " ⚠️ Faltam permissões: " + ", ".join(missing) + "." if missing else ""


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class Config(
    commands.GroupCog, group_name="configurar", group_description="Configure este servidor"
):
    def __init__(self, container):
        self.container = container

    @app_commands.command(
        name="jogos", description="Cria a categoria 🎮 Jogos e os canais (ou use canais existentes)"
    )
    @app_commands.describe(
        conquistas="Opcional — deixe vazio para eu criar o canal",
        tft="Opcional — deixe vazio para eu criar o canal",
        lol="Opcional — deixe vazio para eu criar o canal",
        xbox="Opcional — deixe vazio para eu criar o canal",
        promocoes="Opcional — deixe vazio para eu criar o canal de promoções",
    )
    @permission_check(administrator=True)
    async def games(
        self,
        interaction: discord.Interaction,
        conquistas: discord.TextChannel | None = None,
        tft: discord.TextChannel | None = None,
        lol: discord.TextChannel | None = None,
        xbox: discord.TextChannel | None = None,
        promocoes: discord.TextChannel | None = None,
    ):
        await interaction.response.defer(ephemeral=True, thinking=True)
        if not self.container.game_channel_specs:
            await respond(interaction, "Nenhuma integração de jogos está configurada.")
            return
        guild = interaction.guild
        service = self.container.game_channels
        try:
            category = discord.utils.get(guild.categories, name="🎮 Jogos")
            category_status = "reaproveitada"
            if category is None:
                category = await guild.create_category("🎮 Jogos")
                category_status = "criada"
            channels = []
            supplied_channels = {
                "conquistas": conquistas,
                "tft": tft,
                "lol": lol,
                "xbox": xbox,
                "promocoes": promocoes,
            }
            for key, parameter, name in self.container.game_channel_specs:
                channel = supplied_channels.get(parameter)
                status = "você escolheu" if channel is not None else "já existia (reaproveitado)"
                if channel is None:
                    saved = await service.get_channel(guild.id, key)
                    channel = guild.get_channel(saved) if saved else None
                if channel is None:
                    channel = discord.utils.get(category.text_channels, name=name)
                    if channel is None:
                        channel = await guild.create_text_channel(name, category=category)
                        status = "criado"
                channels.append((key, channel, status))
            for key, channel, _ in channels:
                await service.set_channel(guild.id, key, channel.id)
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
                f"Categoria 🎮 Jogos: {category_status}.\n"
                + "\n".join(f"✅ <#{channel.id}>: {status}" for _, channel, status in channels),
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
        if tipo.value == ChannelKind.ANNOUNCEMENTS.value:
            await self.container.game_channels.set_channel(
                interaction.guild_id, "announcements", canal.id
            )
        await respond(
            interaction,
            "Canal configurado!" + channel_permission_warning(canal, interaction.guild.me),
        )

    @app_commands.command(name="anuncios", description="Escolha ou encontre o canal de anúncios")
    @app_commands.describe(anuncios="Canal de anúncios existente; deixe vazio para procurar")
    async def announcements(
        self, interaction: discord.Interaction, anuncios: discord.TextChannel | None = None
    ):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        channels = self.container.game_channels
        saved = await channels.get_channel(guild.id, "announcements")
        if saved is None:
            settings = await self.container.guild_settings.get(guild.id)
            saved = settings.announcements_channel_id
        channel = anuncios
        if channel is None and saved is not None:
            channel = guild.get_channel(saved)
            if channel is None:
                await respond(
                    interaction,
                    "O canal de anúncios salvo não está disponível. "
                    "Escolha outro com `/configurar anuncios`.",
                )
                return
        if channel is None:
            channel = choose_announcements_channel(guild.text_channels)
        if channel is None:
            await respond(
                interaction,
                "Não encontrei um canal de anúncios. Escolha um canal existente "
                "com `/configurar anuncios anuncios`.",
            )
            return
        await channels.set_channel(guild.id, "announcements", channel.id)
        await self.container.guild_settings.set_channel(
            guild.id, ChannelKind.ANNOUNCEMENTS, channel.id
        )
        await respond(
            interaction,
            f"Canal de anúncios configurado: <#{channel.id}>."
            + channel_permission_warning(channel, guild.me),
        )

    @app_commands.command(name="ver", description="Veja as configurações do servidor")
    async def show(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        settings = await self.container.guild_settings.get(interaction.guild_id)
        announcements = await self.container.game_channels.get_channel(
            interaction.guild_id, "announcements"
        )

        def display(value):
            return f"<#{value}>" if value else "Não configurado"

        await respond(
            interaction,
            f"Quotes: {display(settings.quotes_channel_id)}\n"
            f"Boas-vindas: {display(settings.welcome_channel_id)}\n"
            f"Anúncios: {display(announcements or settings.announcements_channel_id)}",
        )


async def setup(bot, container):
    await bot.add_cog(Config(container))
