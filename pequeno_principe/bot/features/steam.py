import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.game_commands import confirm_unlink, register_game, unregister_game
from pequeno_principe.bot.responses import notice_card, respond, respond_card
from pequeno_principe.ports.achievements import PrivacyRestricted
from pequeno_principe.ports.game_stats import GameNotFound, GameSourceError

PRIVACY = (
    'Na Steam, acesse Perfil > Editar perfil > Privacidade e defina "Detalhes de jogos" '
    "como Público."
)
UNAVAILABLE = "Integração com a Steam não configurada."
ERROR = "Não consegui consultar a Steam agora. Tente novamente."


async def link(container, interaction, perfil):
    if container.steam_links is None:
        await respond(interaction, UNAVAILABLE)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        result = await container.steam_links.link(interaction.guild_id, interaction.user.id, perfil)
    except GameNotFound:
        await respond(
            interaction, "Não encontrei esse perfil Steam. Confira a referência informada."
        )
    except GameSourceError:
        await respond_card(interaction, notice_card(ERROR, title="Não consegui consultar a Steam"))
    else:
        message = (
            "Conta Steam vinculada! Somente conquistas desbloqueadas a partir de agora serão "
            "anunciadas; ignoramos CS2."
        )
        if result.privacy_blocked:
            message += " " + PRIVACY
        elif result.baseline_pending:
            message += " A referência inicial será feita depois."
        await respond(interaction, message)


async def unlink(container, interaction):
    if container.steam_links is None:
        await respond(interaction, UNAVAILABLE)
        return

    async def action(confirmation):
        removed = await container.steam_links.unlink(
            confirmation.guild_id, confirmation.user.id, "steam"
        )
        await respond(
            confirmation, "Conta desvinculada." if removed else "Você não tem conta vinculada."
        )

    await confirm_unlink(
        interaction, action, "Desvincular sua conta e apagar seus dados Steam neste servidor?"
    )


class Steam(commands.Cog):
    steam = app_commands.Group(name="steam", description="Perfil e ranking Steam", guild_only=True)

    def __init__(self, container):
        self.container = container

    async def cog_unload(self):
        unregister_game(self.bot, "steam")

    @steam.command(name="perfil", description="Veja o perfil Steam de um membro")
    async def profile(self, interaction: discord.Interaction, membro: discord.Member | None = None):
        if self.container.steam_links is None or self.container.steam_queries is None:
            await respond(interaction, UNAVAILABLE)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            player = await self.container.steam_links.get_link(
                interaction.guild_id, (membro or interaction.user).id, "steam"
            )
            if player is None:
                await respond(interaction, "Esse membro ainda não vinculou uma conta Steam.")
                return
            profile = await self.container.steam_queries.profile(player.player_id)
            games = await self.container.steam_queries.recent_games(player.player_id)
        except PrivacyRestricted:
            await respond(interaction, PRIVACY)
            return
        except GameSourceError:
            await respond_card(
                interaction, notice_card(ERROR, title="Não consegui consultar a Steam")
            )
            return
        name = discord.utils.escape_markdown(profile.name[:100])
        level = str(profile.score) if profile.score is not None else "oculto"
        lines = []
        for game in games[:5]:
            name_game = discord.utils.escape_markdown(game.name[:100])
            total = str(game.total) if game.total is not None else "?"
            completed = " · 100%" if game.total and game.unlocked >= game.total else ""
            lines.append(f"{name_game} · {game.unlocked}/{total}{completed}")
        await respond(
            interaction,
            f"**{name}**\nNível Steam: {level}\n\nJogos recentes:\n"
            + ("\n".join(lines) or "Nenhum jogo recente."),
            title="Perfil Steam",
        )

    @steam.command(name="ranking", description="Veja o ranking de nível Steam")
    async def ranking(self, interaction: discord.Interaction):
        if self.container.steam_queries is None:
            await respond(interaction, UNAVAILABLE)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            ranking = await self.container.steam_queries.ranking(interaction.guild_id)
        except GameSourceError:
            await respond_card(
                interaction, notice_card(ERROR, title="Não consegui consultar a Steam")
            )
            return
        lines = [
            f"{i}º · {discord.utils.escape_markdown(name[:60])} · nível {score}"
            for i, (_, name, score) in enumerate(
                sorted(ranking, key=lambda row: row[2], reverse=True)[:25], 1
            )
        ]
        await respond(
            interaction,
            "Critério: nível Steam, do maior para o menor.\n"
            + ("\n".join(lines) or "Ainda não há jogadores no ranking."),
            title="Ranking Steam",
        )


async def setup(bot, container):
    cog = Steam(container)
    cog.bot = bot
    await bot.add_cog(cog)

    @app_commands.command(name="steam", description="Vincule seu perfil Steam")
    async def link_command(interaction: discord.Interaction, perfil: str):
        await link(container, interaction, perfil)

    @app_commands.command(name="steam", description="Desvincule sua conta Steam")
    async def unlink_command(interaction: discord.Interaction):
        await unlink(container, interaction)

    register_game(bot, "steam", link_command, unlink_command)
