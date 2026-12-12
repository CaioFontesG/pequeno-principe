import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import respond

PERIODS = [
    app_commands.Choice(name="Hoje", value="hoje"),
    app_commands.Choice(name="7 dias", value="7"),
    app_commands.Choice(name="30 dias", value="30"),
    app_commands.Choice(name="Ano", value="ano"),
    app_commands.Choice(name="Tudo", value="tudo"),
]
MONTHS = (
    "",
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)


def duration(seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}h {minutes:02d}min {seconds:02d}s"


class Stats(commands.Cog):
    stats_group = app_commands.Group(
        name="stats", description="Veja as estatísticas do servidor", guild_only=True
    )

    def __init__(self, bot, container):
        self.bot, self.service, self.clock = bot, container.stats, container.clock

    async def flush(self, guild_id):
        economy = self.bot.get_cog("Economy")
        await economy.flush_and_notify(self.clock.now(), guild_id)

    def tops(self, guild, tops):
        sections = []
        for label, rows, metric in (
            ("💬 Mensagens", tops[0], "messages"),
            ("🎙️ Tempo em call", tops[1], "voice_seconds"),
        ):
            lines = []
            for index, row in enumerate(rows, 1):
                member = guild.get_member(row.user_id)
                name = (
                    discord.utils.escape_markdown(member.display_name)
                    if member
                    else f"Usuário {row.user_id}"
                )
                value = getattr(row, metric)
                formatted = duration(value) if metric == "voice_seconds" else value
                lines.append(f"{index}. {name[:80]} — {formatted}")
            sections.append(f"**{label} — top 5**\n" + ("\n".join(lines) or "Ainda sem atividade."))
        return "\n\n".join(sections)

    async def show(self, interaction, member, period, publico=True):
        await interaction.response.defer(thinking=True, ephemeral=not publico)
        await self.flush(interaction.guild_id)
        total, tops, person = await self.service.stats(
            interaction.guild_id,
            member.id if member else None,
            period.value if period else "30",
            self.clock.now(),
        )
        label = period.name if period else "30 dias"
        if member:
            if not person:
                await respond(
                    interaction, "Ainda não encontrei atividade dessa pessoa nesse período."
                )
                return
            messages, seconds, mrank, vrank = person
            title = f"Stats de {member.display_name} • {label}"[:256]
            intro = (
                f"💬 **{messages}** mensagens • posição **#{mrank}**\n"
                f"🎙️ **{duration(seconds)}** em call • posição **#{vrank}**"
            )
        else:
            title = f"Stats do servidor • {label}"
            intro = f"💬 **{total[0]}** mensagens\n🎙️ **{duration(total[1])}** em call"
        await respond(
            interaction,
            f"{intro}\n\n{self.tops(interaction.guild, tops)}\n\n"
            "Contagem desde que entrei no servidor.",
            title=title,
            ephemeral=not publico,
        )

    @stats_group.command(name="usuario", description="Veja as estatísticas de uma pessoa")
    @app_commands.choices(periodo=PERIODS)
    @app_commands.describe(publico="Compartilhar o resultado no canal")
    async def user(
        self,
        interaction: discord.Interaction,
        usuario: discord.Member | None = None,
        periodo: app_commands.Choice[str] | None = None,
        publico: bool = False,
    ):
        await self.show(interaction, usuario or interaction.user, periodo, publico)

    @stats_group.command(name="servidor", description="Veja as estatísticas do servidor")
    @app_commands.choices(periodo=PERIODS)
    async def server(
        self, interaction: discord.Interaction, periodo: app_commands.Choice[str] | None = None
    ):
        await self.show(interaction, None, periodo)

    @app_commands.command(name="wrapped", description="Veja sua retrospectiva do ano")
    @app_commands.guild_only()
    @app_commands.describe(publico="Compartilhar o resultado no canal")
    async def wrapped(
        self,
        interaction: discord.Interaction,
        ano: app_commands.Range[int, 1, 9999] | None = None,
        usuario: discord.Member | None = None,
        publico: bool = False,
    ):
        await interaction.response.defer(thinking=True, ephemeral=not publico)
        await self.flush(interaction.guild_id)
        year = ano or self.clock.now().astimezone(self.service.timezone).year
        member = usuario or interaction.user
        (_, _, person), highlights, quotes = await self.service.wrapped(
            interaction.guild_id, member.id, year
        )
        if not person or not highlights:
            await respond(interaction, f"Ainda não encontrei atividade dessa pessoa em {year}. ✨")
            return
        messages, seconds, mrank, vrank = person
        day, month, streak = highlights
        await respond(
            interaction,
            f"💬 **{messages}** mensagens • #{mrank} no servidor\n"
            f"🎙️ **{duration(seconds)}** em call • #{vrank} no servidor\n"
            f"📅 Dia mais ativo: **{day:%d/%m/%Y}**\n"
            f"🌙 Mês mais ativo: **{MONTHS[month]}**\n"
            f"🔥 Maior sequência: **{streak} dia(s)**\n"
            f"💭 Quotes suas salvas atualmente: **{quotes}** (total histórico)\n\n"
            "Dia e mês mais ativos consideram mensagens e, em caso de empate, tempo em call. "
            "A contagem começa quando entrei no servidor.",
            title=f"✨ Wrapped {year} • {member.display_name}"[:256],
            ephemeral=not publico,
        )


async def setup(bot, container):
    await bot.add_cog(Stats(bot, container))
