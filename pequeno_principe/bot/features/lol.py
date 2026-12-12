import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.game_commands import (
    confirm_unlink,
    paginate_lines,
    parse_riot_id,
    region_choices,
    register_game,
    riot_ranking_lines,
    unregister_game,
)
from pequeno_principe.bot.responses import respond
from pequeno_principe.domain.game_stats import Queue
from pequeno_principe.ports.game_stats import GameNotFound, GameSourceError


class LoL(commands.Cog):
    lol = app_commands.Group(name="lol", description="Estatísticas de LoL", guild_only=True)

    def __init__(self, container):
        self.container = container

    async def lol_enabled(self, interaction):
        if self.container.lol_source is None:
            await respond(interaction, "Integração com o LoL não configurada.")
            return False
        return True

    async def link_lol(
        self,
        interaction: discord.Interaction,
        riot_id: str,
        regiao: str = "br1",
        zoeira: bool = False,
    ):
        if not await self.lol_enabled(interaction):
            return
        parts = parse_riot_id(riot_id)
        if parts is None:
            await respond(interaction, "Informe seu Riot ID no formato Nick#TAG.")
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self.container.lol_links.link(
                interaction.guild_id,
                interaction.user.id,
                parts[0].strip(),
                parts[1].strip(),
                regiao,
                zoeira,
            )
        except GameNotFound:
            await respond(interaction, "Não encontrei esse Riot ID. Confira nome, tag e região.")
        except GameSourceError:
            await respond(interaction, "Não consegui consultar a Riot agora. Tente novamente.")
        else:
            self.container.lol_profile.invalidate(interaction.guild_id, interaction.user.id)
            self.container.lol_queries.invalidate(interaction.guild_id, interaction.user.id)
            await respond(
                interaction,
                "Conta de LoL vinculada! Suas partidas poderão ser compartilhadas neste servidor. "
                "Use /desvincular lol para sair.",
            )

    async def unlink_lol(self, interaction: discord.Interaction):
        if not await self.lol_enabled(interaction):
            return

        async def action(confirmation):
            removed = await self.container.lol_links.unlink(
                confirmation.guild_id, confirmation.user.id
            )
            self.container.lol_profile.invalidate(confirmation.guild_id, confirmation.user.id)
            self.container.lol_queries.invalidate(confirmation.guild_id, confirmation.user.id)
            await respond(
                confirmation, "Conta desvinculada." if removed else "Você não tem conta vinculada."
            )

        await confirm_unlink(
            interaction,
            action,
            "Desvincular sua conta e apagar seus dados de LoL neste servidor?",
        )

    @lol.command(name="perfil", description="Veja o perfil de LoL")
    @app_commands.guild_only()
    async def lol_profile(
        self, interaction: discord.Interaction, membro: discord.Member | None = None
    ):
        if not await self.lol_enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        link = await self.container.lol_links.get_link(
            interaction.guild_id, (membro or interaction.user).id
        )
        if not link:
            await respond(interaction, "Esse membro ainda não vinculou uma conta de LoL.")
            return
        try:
            profile = await self.container.lol_profile.profile(link)
        except GameSourceError:
            await respond(interaction, "Não consegui consultar a Riot agora. Tente novamente.")
            return
        ranks = []
        for queue, label in ((Queue.RANKED_SOLO_5x5, "Solo"), (Queue.RANKED_FLEX_SR, "Flex")):
            rank = profile.ranks.get(queue)
            ranks.append(
                f"{label}: {rank.tier.value} {rank.division or ''} · {rank.points} PdL"
                if rank
                else f"{label}: sem ranque"
            )
        matches = (
            "\n".join(
                f"{'Vitória' if p.win else 'Derrota'} · "
                f"{discord.utils.escape_markdown(p.champion)[:60]} · "
                f"{p.kills}/{p.deaths}/{p.assists}"
                for p in profile.matches
            )
            or "Nenhuma partida recente."
        )
        champions = (
            ", ".join(
                f"{discord.utils.escape_markdown(name)[:60]} ({count})"
                for name, count in profile.champions[:5]
            )
            or "—"
        )
        winrate = f"{profile.winrate:.0f}%" if profile.winrate is not None else "—"
        await respond(
            interaction,
            f"**{discord.utils.escape_markdown(link.name)[:60]}#{discord.utils.escape_markdown(link.tag)[:20]}**\n"
            + "\n".join(ranks)
            + f"\nWinrate recente: {winrate}\nCampeões: {champions}"
            + f"\n\nÚltimas partidas:\n{matches}",
        )

    @lol.command(name="maestria", description="Veja as maiores maestrias de um membro")
    async def lol_mastery(
        self, interaction: discord.Interaction, membro: discord.Member | None = None
    ):
        if not await self.lol_enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        link = await self.container.lol_links.get_link(
            interaction.guild_id, (membro or interaction.user).id
        )
        if not link:
            await respond(interaction, "Esse membro ainda não vinculou uma conta de LoL.")
            return
        try:
            masteries = await self.container.lol_queries.masteries(link)
            lines = []
            for mastery in sorted(masteries, key=lambda item: item.points, reverse=True)[:10]:
                name = await self.container.game_names.resolve("champion", str(mastery.champion))
                lines.append(
                    f"{discord.utils.escape_markdown(name)[:80]} · nível {mastery.level} · "
                    f"{mastery.points:,} pontos"
                )
        except GameSourceError:
            await respond(interaction, "Não consegui consultar a Riot agora. Tente novamente.")
            return
        await respond(
            interaction, "\n".join(lines) or "Nenhuma maestria encontrada.", title="Maestria LoL"
        )

    @lol.command(name="aovivo", description="Veja quem está jogando LoL agora")
    async def lol_live(self, interaction: discord.Interaction):
        if not await self.lol_enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            games = await self.container.lol_queries.live_games(interaction.guild_id)
            lines = []
            for link, _, champion in games:
                name = (
                    await self.container.game_names.resolve("champion", champion)
                    if champion
                    else "Desconhecido"
                )
                lines.append(
                    f"{discord.utils.escape_markdown(link.name)[:60]}#"
                    f"{discord.utils.escape_markdown(link.tag)[:20]} · "
                    f"{discord.utils.escape_markdown(name)[:80]}"
                )
        except GameSourceError:
            await respond(interaction, "Não consegui consultar a Riot agora. Tente novamente.")
            return
        pages = paginate_lines(lines)
        for page in pages or ["Nenhum jogador vinculado está em partida agora."]:
            await respond(interaction, page, title="LoL ao vivo")

    @lol.command(name="ranking", description="Veja o ranking solo de LoL do servidor")
    @app_commands.guild_only()
    async def lol_ranking(self, interaction: discord.Interaction):
        if not await self.lol_enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        ranking = await self.container.lol_ranking.ranking(interaction.guild_id)
        lines = riot_ranking_lines(ranking)
        await respond(
            interaction,
            "\n".join(lines) or "Ainda não há jogadores ranqueados.",
            title="Ranking LoL · Solo",
        )

    async def cog_unload(self):
        unregister_game(self.bot, "lol")


async def setup(bot, container):
    cog = LoL(container)
    cog.bot = bot
    await bot.add_cog(cog)

    @app_commands.command(name="lol", description="Vincule seu Riot ID ao LoL")
    @app_commands.guild_only()
    @app_commands.choices(regiao=region_choices())
    async def link(
        interaction: discord.Interaction, riot_id: str, regiao: str = "br1", zoeira: bool = False
    ):
        await cog.link_lol(interaction, riot_id, regiao, zoeira)

    @app_commands.command(name="lol", description="Desvincule sua conta de LoL")
    @app_commands.guild_only()
    async def unlink(interaction: discord.Interaction):
        await cog.unlink_lol(interaction)

    register_game(bot, "lol", link, unlink)
