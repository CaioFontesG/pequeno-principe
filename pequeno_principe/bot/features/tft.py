import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.game_commands import (
    confirm_unlink,
    parse_riot_id,
    region_choices,
    register_game,
    riot_ranking_lines,
    unregister_game,
)
from pequeno_principe.bot.responses import respond
from pequeno_principe.ports.game_stats import GameNotFound, GameSourceError


class TFT(commands.Cog):
    tft = app_commands.Group(name="tft", description="Estatísticas de TFT", guild_only=True)

    def __init__(self, container):
        self.container = container

    async def enabled(self, interaction):
        if self.container.tft_source is None:
            await respond(interaction, "Integração com o TFT não configurada.")
            return False
        return True

    async def link(self, interaction: discord.Interaction, riot_id: str, regiao: str = "br1"):
        if not await self.enabled(interaction):
            return
        parts = parse_riot_id(riot_id)
        if parts is None:
            await respond(interaction, "Informe seu Riot ID no formato Nick#TAG.")
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self.container.tft_links.link(
                interaction.guild_id,
                interaction.user.id,
                parts[0].strip(),
                parts[1].strip(),
                regiao,
            )
        except GameNotFound:
            await respond(interaction, "Não encontrei esse Riot ID. Confira nome, tag e região.")
        except GameSourceError:
            await respond(interaction, "Não consegui consultar a Riot agora. Tente novamente.")
        else:
            await respond(
                interaction,
                "Conta vinculada! A participação é voluntária: suas ranqueadas serão postadas "
                "nos canais de jogos. Use /desvincular tft para sair.",
            )

    async def unlink(self, interaction: discord.Interaction):
        if not await self.enabled(interaction):
            return

        async def action(confirmation):
            removed = await self.container.tft_links.unlink(
                confirmation.guild_id, confirmation.user.id
            )
            await respond(
                confirmation, "Conta desvinculada." if removed else "Você não tem conta vinculada."
            )

        await confirm_unlink(
            interaction,
            action,
            "Desvincular sua conta e apagar seus dados de TFT neste servidor?",
        )

    @tft.command(name="perfil", description="Veja o perfil de TFT")
    @app_commands.guild_only()
    async def profile(self, interaction: discord.Interaction, membro: discord.Member | None = None):
        if not await self.enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        member = membro or interaction.user
        link = await self.container.tft_links.get_link(interaction.guild_id, member.id)
        if not link:
            await respond(interaction, "Esse membro ainda não vinculou uma conta de TFT.")
            return
        try:
            profile = await self.container.tft_profile.profile(link)
        except GameSourceError:
            await respond(interaction, "Não consegui consultar a Riot agora. Tente novamente.")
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

    async def cog_unload(self):
        unregister_game(self.bot, "tft")


async def setup(bot, container):
    cog = TFT(container)
    cog.bot = bot
    await bot.add_cog(cog)

    @app_commands.command(name="tft", description="Vincule seu Riot ID ao TFT")
    @app_commands.guild_only()
    @app_commands.choices(regiao=region_choices())
    async def link(interaction: discord.Interaction, riot_id: str, regiao: str = "br1"):
        await cog.link(interaction, riot_id, regiao)

    @app_commands.command(name="tft", description="Pare de compartilhar suas partidas")
    @app_commands.guild_only()
    async def unlink(interaction: discord.Interaction):
        await cog.unlink(interaction)

    register_game(bot, "tft", link, unlink)
