import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.game_commands import (
    confirm_unlink,
    paginate_lines,
    register_game,
    unregister_game,
)
from pequeno_principe.bot.responses import notice_card, respond, respond_card
from pequeno_principe.ports.achievements import AmbiguousPlayer, PrivacyRestricted
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameSourceError,
    GameUnauthorized,
    GameUnavailable,
)


def error_message(error):
    if isinstance(error, AmbiguousPlayer):
        return "Há mais de uma conta com esse nome. Informe também o sufixo (Nome#1234)."
    if isinstance(error, GameNotFound):
        return "Não encontrei essa conta Xbox. Confira a gamertag."
    if isinstance(error, PrivacyRestricted):
        return "A privacidade desta conta impede a consulta. Ajuste as opções para Todos."
    if isinstance(error, GameRateLimited):
        return "O limite de consultas do Xbox foi atingido. Tente novamente mais tarde."
    if isinstance(error, GameUnauthorized):
        return "A integração Xbox não conseguiu se autenticar. Avise a administração."
    if isinstance(error, GameUnavailable):
        return "O serviço Xbox está indisponível agora. Tente novamente mais tarde."
    return "Não consegui consultar o Xbox agora. Tente novamente."


@app_commands.guild_only()
class Xbox(commands.GroupCog, group_name="xbox", group_description="Conta e jogos Xbox"):
    def __init__(self, container):
        self.container = container

    async def enabled(self, interaction):
        if self.container.xbox_source is None:
            await respond(interaction, "Integração com o Xbox não configurada.")
            return False
        return True

    async def link(self, interaction, gamertag):
        if not await self.enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            result = await self.container.xbox_links.link(
                interaction.guild_id, interaction.user.id, gamertag.strip()
            )
        except GameSourceError as error:
            await respond_card(
                interaction,
                notice_card(error_message(error), title="Não consegui consultar o Xbox"),
            )
            return
        status = (
            "A privacidade está bloqueando a coleta agora; a referência inicial está pendente."
            if result.privacy_blocked
            else "A referência inicial está pendente; tentaremos novamente."
            if result.baseline_pending
            else "Referência inicial registrada."
        )
        await respond(
            interaction,
            "Conta Xbox vinculada! A participação é voluntária e as publicações ficam visíveis "
            "nos canais de jogos. Nada desbloqueado antes do vínculo será anunciado. "
            "Na Xbox, use Todos em Configurações > Privacidade e segurança online para histórico "
            "de jogos, conquistas e status online. " + status,
        )

    async def unlink(self, interaction):
        if not await self.enabled(interaction):
            return

        async def action(confirmation):
            removed = await self.container.xbox_links.unlink(
                confirmation.guild_id, confirmation.user.id, "xbox"
            )
            await respond(
                confirmation, "Conta desvinculada." if removed else "Você não tem conta vinculada."
            )

        await confirm_unlink(
            interaction,
            action,
            "Desvincular sua conta e apagar seus dados Xbox neste servidor?",
        )

    @app_commands.command(name="perfil", description="Veja o perfil Xbox de um membro")
    async def profile(self, interaction: discord.Interaction, membro: discord.Member | None = None):
        if not await self.enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        link = await self.container.xbox_links.get_link(
            interaction.guild_id, (membro or interaction.user).id, "xbox"
        )
        if not link:
            await respond(interaction, "Esse membro ainda não vinculou uma conta Xbox.")
            return
        try:
            profile = await self.container.xbox_queries.profile(link.player_id)
        except GameSourceError as error:
            await respond_card(
                interaction,
                notice_card(error_message(error), title="Não consegui consultar o Xbox"),
            )
            return
        score = f"{profile.score:,} G" if profile.score is not None else "indisponível"
        try:
            games = await self.container.xbox_queries.recent_games(link.player_id)
        except PrivacyRestricted:
            games = None
        except GameSourceError as error:
            await respond_card(
                interaction,
                notice_card(error_message(error), title="Não consegui consultar o Xbox"),
            )
            return
        lines = [f"**{discord.utils.escape_markdown(link.name)[:100]}**", f"Gamerscore: {score}"]
        if games is None or (not games and profile.score is not None and profile.score > 0):
            lines.append(
                'O histórico de jogos é privado. Ajuste a privacidade do Xbox para "Todos".'
            )
        elif games:
            lines.append("\n**Jogos recentes**")
            games = sorted(
                games,
                key=lambda game: (game.last_played is not None, game.last_played),
                reverse=True,
            )
            for game in games[:5]:
                achievements = str(game.unlocked)
                if game.total is not None:
                    achievements += f"/{game.total}"
                points = ""
                if game.score is not None:
                    points = f" · {game.score:,}"
                    if game.total_score is not None:
                        points += f"/{game.total_score:,}"
                    points += " G"
                trophy = " 🏆" if game.completed else ""
                lines.append(
                    f"• {discord.utils.escape_markdown(game.name)[:100]}{trophy}"
                    f" · {achievements} conquistas{points}"
                )
        await respond(
            interaction,
            "\n".join(lines),
            title="Perfil Xbox",
        )

    @app_commands.command(name="ranking", description="Veja o ranking Xbox do servidor")
    async def ranking(self, interaction: discord.Interaction):
        if not await self.enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        rows = await self.container.xbox_queries.ranking(interaction.guild_id)
        lines = [
            f"{i}º · {discord.utils.escape_markdown(name)[:60]} · {score:,} G"
            for i, (_, name, score) in enumerate(rows[:25], 1)
        ]
        await respond(
            interaction,
            "\n".join(lines) or "Ainda não há gamerscores registrados.",
            title="Ranking Xbox",
        )

    @app_commands.command(name="online", description="Veja quem está jogando no Xbox")
    async def online(self, interaction: discord.Interaction):
        if not await self.enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            players = await self.container.xbox_queries.online(interaction.guild_id)
        except GameSourceError as error:
            await respond_card(
                interaction,
                notice_card(error_message(error), title="Não consegui consultar o Xbox"),
            )
            return
        lines = [
            f"{discord.utils.escape_markdown(player.name)[:60]} · "
            f"{discord.utils.escape_markdown(game)[:80]}"
            for player, game in players
        ]
        pages = paginate_lines(lines)
        for page in pages or ["Nenhum jogador vinculado está jogando agora."]:
            await respond(interaction, page, title="Xbox online")

    async def cog_unload(self):
        unregister_game(self.bot, "xbox")


async def setup(bot, container):
    cog = Xbox(container)
    cog.bot = bot
    await bot.add_cog(cog)

    @app_commands.command(name="xbox", description="Vincule sua gamertag Xbox")
    @app_commands.guild_only()
    async def link(interaction: discord.Interaction, gamertag: str):
        await cog.link(interaction, gamertag)

    @app_commands.command(name="xbox", description="Desvincule sua conta Xbox")
    @app_commands.guild_only()
    async def unlink(interaction: discord.Interaction):
        await cog.unlink(interaction)

    register_game(bot, "xbox", link, unlink)
