import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.game_commands import (
    confirm_unlink,
    parse_riot_id,
    region_choices,
    register_game,
    unregister_game,
)
from pequeno_principe.bot.responses import respond
from pequeno_principe.services.riot_link import LinkStatus


class Riot(commands.Cog):
    def __init__(self, container):
        self.container = container

    async def link(self, interaction, riot_id, regiao="br1", zoeira=None):
        await interaction.response.defer(ephemeral=True, thinking=True)
        parts = parse_riot_id(riot_id)
        if parts is None:
            await respond(interaction, "Informe seu Riot ID no formato Nick#TAG.")
            return
        results = await self.container.riot_links.link(
            interaction.guild_id, interaction.user.id, *parts, regiao, zoeira
        )
        messages = {
            LinkStatus.LINKED: "Conta vinculada!",
            LinkStatus.UPDATED: "Vínculo atualizado!",
            LinkStatus.NOT_CONFIGURED: "Integração não configurada.",
            LinkStatus.NOT_FOUND: "Não encontrei esse Riot ID. Confira nome, tag e região.",
            LinkStatus.UNAVAILABLE: "Não consegui consultar a Riot agora. Tente novamente.",
        }
        name = discord.utils.escape_mentions(discord.utils.escape_markdown("#".join(parts)))
        lines = [f"**{result.game.upper()}**: {messages[result.status]}" for result in results]
        await respond(
            interaction,
            f"Riot ID: {name}\n"
            + "\n".join(lines)
            + "\nA participação é voluntária: suas partidas poderão ser compartilhadas "
            "nos canais de jogos. Use /desvincular riot para sair.",
        )

    async def unlink(self, interaction):
        async def action(confirmation):
            removed = await self.container.riot_links.unlink(
                confirmation.guild_id, confirmation.user.id
            )
            await respond(
                confirmation,
                "Contas desvinculadas."
                if any(removed.values())
                else "Você não tem conta vinculada.",
            )

        await confirm_unlink(
            interaction,
            action,
            "Desvincular suas contas e apagar seus dados de TFT e LoL neste servidor?",
        )

    async def cog_unload(self):
        unregister_game(self.bot, "riot")


async def setup(bot, container):
    cog = Riot(container)
    cog.bot = bot
    await bot.add_cog(cog)

    @app_commands.command(name="riot", description="Vincule seu Riot ID ao TFT e LoL")
    @app_commands.guild_only()
    @app_commands.choices(regiao=region_choices())
    async def link(
        interaction: discord.Interaction,
        riot_id: str,
        regiao: str = "br1",
        zoeira: bool | None = None,
    ):
        await cog.link(interaction, riot_id, regiao, zoeira)

    @app_commands.command(name="riot", description="Desvincule suas contas de TFT e LoL")
    @app_commands.guild_only()
    async def unlink(interaction: discord.Interaction):
        await cog.unlink(interaction)

    register_game(bot, "riot", link, unlink)
