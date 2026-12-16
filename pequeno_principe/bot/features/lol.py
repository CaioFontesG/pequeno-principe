import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.game_commands import (
    paginate_lines,
    riot_ranking_lines,
)
from pequeno_principe.bot.responses import notice_card, respond, respond_card
from pequeno_principe.domain.game_stats import Queue
from pequeno_principe.ports.game_stats import GameSourceError


class LoL(commands.Cog):
    lol = app_commands.Group(name="lol", description="Estatísticas de LoL", guild_only=True)

    def __init__(self, container):
        self.container = container

    async def lol_enabled(self, interaction):
        if self.container.lol_source is None:
            await respond(interaction, "Integração com o LoL não configurada.")
            return False
        return True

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
            await respond(
                interaction,
                "Esse membro ainda não vinculou uma conta de LoL. "
                "Use /vincular riot para participar.",
            )
            return
        try:
            profile = await self.container.lol_profile.profile(link)
        except GameSourceError:
            await respond_card(
                interaction,
                notice_card(
                    "Não consegui consultar a Riot agora. Tente novamente.",
                    title="Não consegui consultar a Riot",
                ),
            )
            return
        ranks = []
        for queue, label in ((Queue.RANKED_SOLO_5x5, "Solo"), (Queue.RANKED_FLEX_SR, "Flex")):
            rank = profile.ranks.get(queue)
            ranks.append(
                f"{label}: {rank.tier.value} {rank.division or ''}"
                + (f" · {rank.points} PdL" if rank.points is not None else "")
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
            await respond(
                interaction,
                "Esse membro ainda não vinculou uma conta de LoL. "
                "Use /vincular riot para participar.",
            )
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
            await respond_card(
                interaction,
                notice_card(
                    "Não consegui consultar a Riot agora. Tente novamente.",
                    title="Não consegui consultar a Riot",
                ),
            )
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
            await respond_card(
                interaction,
                notice_card(
                    "Não consegui consultar a Riot agora. Tente novamente.",
                    title="Não consegui consultar a Riot",
                ),
            )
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


async def setup(bot, container):
    await bot.add_cog(LoL(container))
