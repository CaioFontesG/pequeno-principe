import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.confirmation import Confirm
from pequeno_principe.bot.features import steam as steam_commands
from pequeno_principe.bot.responses import respond
from pequeno_principe.ports.game_stats import GameNotFound, GameSourceError


class TFT(commands.Cog):
    vincular = app_commands.Group(
        name="vincular", description="Vincule uma conta de jogo", guild_only=True
    )
    desvincular = app_commands.Group(
        name="desvincular", description="Desvincule uma conta de jogo", guild_only=True
    )
    tft = app_commands.Group(name="tft", description="Estatísticas de TFT", guild_only=True)

    lol = app_commands.Group(name="lol", description="Estatísticas de LoL", guild_only=True)

    def __init__(self, container):
        self.container = container

    async def enabled(self, interaction):
        if self.container.tft_source is None:
            await respond(interaction, "Integração com o TFT não configurada.")
            return False
        return True

    @vincular.command(name="tft", description="Vincule seu Riot ID ao TFT")
    @app_commands.guild_only()
    @app_commands.choices(
        regiao=[
            app_commands.Choice(name=n, value=v)
            for n, v in [
                ("Brasil", "br1"),
                ("América do Norte", "na1"),
                ("América Latina Norte", "la1"),
                ("América Latina Sul", "la2"),
                ("Europa Oeste", "euw1"),
                ("Europa Nordeste", "eun1"),
                ("Coreia", "kr"),
                ("Japão", "jp1"),
                ("Oceania", "oc1"),
            ]
        ]
    )
    async def link(self, interaction: discord.Interaction, riot_id: str, regiao: str = "br1"):
        if not await self.enabled(interaction):
            return
        parts = riot_id.rsplit("#", 1)
        if len(parts) != 2 or not all(p.strip() for p in parts):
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

    @desvincular.command(name="tft", description="Pare de compartilhar suas partidas")
    @app_commands.guild_only()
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

        view = Confirm(interaction.user.id, action)
        await interaction.response.send_message(
            "Desvincular sua conta e apagar seus dados de TFT neste servidor?",
            ephemeral=True,
            view=view,
        )
        view.message = await interaction.original_response()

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
        lines = [
            f"{i}º · {discord.utils.escape_markdown(link.name)[:60]} · "
            f"{rank.tier.value} {rank.division or ''} · {rank.points} PdL"
            for i, (link, rank) in enumerate(ranking[:25], 1)
        ]
        await respond(
            interaction,
            "\n".join(lines) or "Ainda não há jogadores ranqueados.",
            title="Ranking TFT",
        )

    async def lol_enabled(self, interaction):
        if self.container.lol_source is None:
            await respond(interaction, "Integração com o LoL não configurada.")
            return False
        return True

    @vincular.command(name="steam", description="Vincule seu perfil Steam")
    async def link_steam(self, interaction: discord.Interaction, perfil: str):
        await steam_commands.link(self.container, interaction, perfil)

    @desvincular.command(name="steam", description="Desvincule sua conta Steam")
    async def unlink_steam(self, interaction: discord.Interaction):
        await steam_commands.unlink(self.container, interaction)

    @vincular.command(name="lol", description="Vincule seu Riot ID ao LoL")
    @app_commands.guild_only()
    @app_commands.choices(
        regiao=[
            app_commands.Choice(name=n, value=v)
            for n, v in [
                ("Brasil", "br1"),
                ("América do Norte", "na1"),
                ("América Latina Norte", "la1"),
                ("América Latina Sul", "la2"),
                ("Europa Oeste", "euw1"),
                ("Europa Nordeste", "eun1"),
                ("Coreia", "kr"),
                ("Japão", "jp1"),
                ("Oceania", "oc1"),
            ]
        ]
    )
    async def link_lol(
        self,
        interaction: discord.Interaction,
        riot_id: str,
        regiao: str = "br1",
        zoeira: bool = False,
    ):
        if not await self.lol_enabled(interaction):
            return
        parts = riot_id.rsplit("#", 1)
        if len(parts) != 2 or not all(part.strip() for part in parts):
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

    @desvincular.command(name="lol", description="Desvincule sua conta de LoL")
    @app_commands.guild_only()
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

        view = Confirm(interaction.user.id, action)
        await interaction.response.send_message(
            "Desvincular sua conta e apagar seus dados de LoL neste servidor?",
            ephemeral=True,
            view=view,
        )
        view.message = await interaction.original_response()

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
        from pequeno_principe.domain.game_stats import Queue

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
        pages = []
        for line in lines:
            if not pages or len(pages[-1]) + len(line) + 1 > 3500:
                pages.append(line)
            else:
                pages[-1] += "\n" + line
        for page in pages or ["Nenhum jogador vinculado está em partida agora."]:
            await respond(interaction, page, title="LoL ao vivo")

    @lol.command(name="ranking", description="Veja o ranking solo de LoL do servidor")
    @app_commands.guild_only()
    async def lol_ranking(self, interaction: discord.Interaction):
        if not await self.lol_enabled(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        ranking = await self.container.lol_ranking.ranking(interaction.guild_id)
        lines = [
            f"{i}º · {discord.utils.escape_markdown(link.name)[:60]} · "
            f"{rank.tier.value} {rank.division or ''} · {rank.points} PdL"
            for i, (link, rank) in enumerate(ranking[:25], 1)
        ]
        await respond(
            interaction,
            "\n".join(lines) or "Ainda não há jogadores ranqueados.",
            title="Ranking LoL · Solo",
        )


async def setup(bot, container):
    await bot.add_cog(TFT(container))
