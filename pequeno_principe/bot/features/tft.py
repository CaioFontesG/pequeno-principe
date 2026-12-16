import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.game_commands import (
    riot_ranking_lines,
)
from pequeno_principe.bot.responses import notice_card, respond, respond_card
from pequeno_principe.ports.game_stats import GameSourceError


class TFT(commands.Cog):
    tft = app_commands.Group(name="tft", description="Estatísticas de TFT", guild_only=True)

    def __init__(self, container):
        self.container = container

    async def enabled(self, interaction):
        if self.container.tft_source is None:
            await respond(interaction, "Integração com o TFT não configurada.")
            return False
        return True

    @tft.command(name="perfil", description="Veja o perfil de TFT")
    @app_commands.guild_only()
    async def profile(self, interaction: discord.Interaction, membro: discord.Member | None = None):
        if not await self.enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        member = membro or interaction.user
        link = await self.container.tft_links.get_link(interaction.guild_id, member.id)
        if not link:
            await respond(
                interaction,
                "Esse membro ainda não vinculou uma conta de TFT. "
                "Use /vincular riot para participar.",
            )
            return
        try:
            profile = await self.container.tft_profile.profile(link)
        except GameSourceError:
            await respond_card(
                interaction,
                notice_card(
                    "Não consegui consultar a Riot agora. Tente novamente.",
                    title="Não consegui consultar a Riot",
                ),
            )
            return
        ranks = (
            "\n".join(
                f"{q.value}: {r.tier.value} {getattr(r, 'division', '') or ''}"
                for q, r in profile.ranks.items()
            )
            or "Ainda sem ranque."
        )
        average = f"{profile.average:.1f}" if profile.average is not None else "—"
        top = f"{profile.top_four_percent:.0f}%" if profile.top_four_percent is not None else "—"
        await respond(
            interaction,
            f"**{discord.utils.escape_markdown(link.name)}#"
            f"{discord.utils.escape_markdown(link.tag)}**\n{ranks}\n"
            f"Média: {average} · Top 4: {top}\n"
            f"Traço mais usado: {profile.most_used_trait or '—'}",
        )

    @tft.command(name="ranking", description="Veja o ranking de TFT do servidor")
    @app_commands.guild_only()
    async def ranking(self, interaction: discord.Interaction):
        if not await self.enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        ranking = await self.container.tft_ranking.ranking(interaction.guild_id)
        lines = riot_ranking_lines(ranking)
        await respond(
            interaction,
            "\n".join(lines) or "Ainda não há jogadores ranqueados.",
            title="Ranking TFT",
        )


async def setup(bot, container):
    await bot.add_cog(TFT(container))
