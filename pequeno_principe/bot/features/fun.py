from contextlib import suppress
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.channels import resolve_posting_channel
from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.fun import Quote
from pequeno_principe.domain.guild_settings import ChannelKind


def audience_can_see_source(guild, source, destination):
    """Fail closed if the full audience or thread membership is unverifiable."""
    if source is None or destination is None:
        return False
    if isinstance(source, discord.Thread) or isinstance(destination, discord.Thread):
        return False
    if not guild.chunked or guild.member_count != len(guild.members):
        return False
    try:
        return all(
            not destination.permissions_for(member).view_channel
            or source.permissions_for(member).view_channel
            for member in guild.members
        )
    except AttributeError, TypeError:
        return False


def quote_embed(quote, image=None):
    content = discord.utils.escape_mentions(quote.content)
    result = embed(content[:3800], title=f"📌 Frase #{quote.id}")
    result.set_author(name=discord.utils.escape_mentions(quote.author_name)[:256])
    result.add_field(
        name="Original",
        value=f"[Abrir mensagem](https://discord.com/channels/{quote.guild_id}/{quote.channel_id}/{quote.message_id})",
    )
    if image:
        result.set_image(url=image)
    return result


def image_url(message):
    return next(
        (
            a.url
            for a in message.attachments
            if a.content_type and a.content_type.startswith("image/")
        ),
        None,
    )


class ConfirmDelete(discord.ui.View):
    def __init__(self, service, quote, user_id, manager):
        super().__init__(timeout=60)
        self.service, self.quote, self.user_id, self.manager = service, quote, user_id, manager

    async def interaction_check(self, interaction):
        if interaction.user.id == self.user_id:
            return True
        await respond(interaction, "Essa confirmação pertence a outra pessoa.")
        return False

    @discord.ui.button(label="Remover", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        manager = self.manager and interaction.permissions.manage_guild
        removed = await self.service.quotes.delete(
            interaction.guild_id, self.quote.id, None if manager else interaction.user.id
        )
        self.stop()
        await interaction.response.edit_message(
            embed=embed(
                "Frase removida!"
                if removed
                else "Não encontrei a frase ou você não pode removê-la."
            ),
            view=None,
        )

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        self.stop()
        await interaction.response.edit_message(
            embed=embed("Tudo certo, frase mantida."), view=None
        )


class Fun(commands.Cog):
    def __init__(self, bot, container):
        self.bot, self.container, self.service = bot, container, container.fun

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        if (
            not payload.guild_id
            or str(payload.emoji) != "📌"
            or (payload.member and payload.member.bot)
        ):
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        channel = guild.get_channel_or_thread(payload.channel_id)
        if channel is None:
            return
        try:
            message = await channel.fetch_message(payload.message_id)
            if message.author.bot or not message.content.strip():
                return
            quote = await self.service.save(
                Quote(
                    0,
                    guild.id,
                    channel.id,
                    message.id,
                    message.author.id,
                    message.author.display_name,
                    message.content,
                )
            )
            if quote is None:
                return
            destination = await resolve_posting_channel(
                guild, self.container.guild_settings, ChannelKind.QUOTES
            )
            if destination and audience_can_see_source(guild, channel, destination):
                await destination.send(
                    embed=quote_embed(quote, image_url(message)),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        except discord.Forbidden, discord.NotFound, discord.HTTPException:
            return

    @app_commands.command(name="quote", description="Encontre uma frase aleatória")
    @app_commands.guild_only()
    async def quote(self, interaction: discord.Interaction, usuario: discord.Member | None = None):
        await interaction.response.defer(thinking=True)
        quote = await self.service.quotes.random(
            interaction.guild_id,
            usuario.id if usuario else None,
            self.service.random,
            lambda channel_id: audience_can_see_source(
                interaction.guild,
                interaction.guild.get_channel_or_thread(channel_id),
                interaction.channel,
            ),
        )
        if quote is None:
            await respond(
                interaction, "Ainda não encontrei nenhuma frase por aqui.", ephemeral=False
            )
            return
        image = None
        channel = interaction.guild.get_channel_or_thread(quote.channel_id)
        if channel:
            with suppress(discord.Forbidden, discord.NotFound, discord.HTTPException):
                image = image_url(await channel.fetch_message(quote.message_id))
        await interaction.followup.send(
            embed=quote_embed(quote, image), allowed_mentions=discord.AllowedMentions.none()
        )

    @app_commands.command(name="quoteremover", description="Remova uma frase sua")
    @app_commands.guild_only()
    async def remove_quote(self, interaction: discord.Interaction, id: str):
        if not id.isdecimal() or len(id) > 18:
            await respond(interaction, "Informe um ID de frase válido.")
            return
        quote = await self.service.quotes.get(interaction.guild_id, int(id))
        manager = interaction.permissions.manage_guild
        if quote is None or (quote.author_id != interaction.user.id and not manager):
            await respond(interaction, "Não encontrei a frase ou você não pode removê-la.")
            return
        await interaction.response.send_message(
            embed=embed(f"Remover a frase #{quote.id}?"),
            view=ConfirmDelete(self.service, quote, interaction.user.id, manager),
            ephemeral=True,
        )

    @app_commands.command(name="sortear", description="Sorteie alguém ou uma opção")
    @app_commands.guild_only()
    @app_commands.choices(
        origem=[
            app_commands.Choice(name="Servidor", value="servidor"),
            app_commands.Choice(name="Minha call", value="call"),
            app_commands.Choice(name="Lista", value="lista"),
        ]
    )
    async def draw(
        self, interaction: discord.Interaction, origem: app_commands.Choice[str], opcoes: str = ""
    ):
        if origem.value == "lista":
            values = [v.strip() for v in opcoes.split(",") if v.strip()]
            if not values:
                return await respond(
                    interaction,
                    "Separe as opções por vírgula, por exemplo: pizza, sushi, hambúrguer.",
                )
        elif origem.value == "call":
            voice = interaction.user.voice
            if not voice or not voice.channel:
                return await respond(
                    interaction, "Entre em um canal de voz para sortear alguém da sua call."
                )
            values = (
                [m.display_name for m in voice.channel.members if not m.bot]
                if voice and voice.channel
                else []
            )
        else:
            values = [m.display_name for m in interaction.guild.members if not m.bot]
        if not values:
            await respond(interaction, "Não encontrei pessoas para sortear. Tente outra origem.")
            return
        await interaction.response.defer(thinking=True)
        result = discord.utils.escape_mentions(self.service.random.choice(values))
        await respond(
            interaction,
            f"🎉 Sorteado: **{discord.utils.escape_markdown(result)[:1000]}**",
            ephemeral=False,
        )

    @app_commands.command(name="votar", description="Crie uma enquete do Discord")
    @app_commands.guild_only()
    async def poll(
        self,
        interaction: discord.Interaction,
        pergunta: str,
        opcoes: str,
        horas: app_commands.Range[int, 1, 768] = 24,
    ):
        answers = [v.strip() for v in opcoes.split(",")]
        if (
            not 1 <= len(pergunta.strip()) <= 300
            or not 2 <= len(answers) <= 10
            or any(not 1 <= len(v) <= 55 for v in answers)
        ):
            await respond(
                interaction,
                "Use pergunta de até 300 caracteres e 2 a 10 opções de até 55 caracteres, "
                "separadas por vírgula.",
            )
            return
        poll = discord.Poll(question=pergunta.strip(), duration=timedelta(hours=horas))
        for answer in answers:
            poll.add_answer(text=answer)
        await interaction.response.send_message(
            poll=poll, allowed_mentions=discord.AllowedMentions.none()
        )

    @app_commands.command(name="8ball", description="Pergunte à bola mágica")
    @app_commands.guild_only()
    async def eight_ball(self, interaction: discord.Interaction, pergunta: str):
        answer = self.service.random.choice(
            (
                "Com certeza!",
                "Parece que sim.",
                "Talvez...",
                "Melhor perguntar depois.",
                "Acho que não.",
                "Nem pensar!",
            )
        )
        await respond(interaction, f"🎱 {answer}", ephemeral=False)

    @app_commands.command(name="dado", description="Role dados, por exemplo 2d6+1")
    @app_commands.guild_only()
    async def dice(self, interaction: discord.Interaction, expressao: str = "1d6"):
        try:
            rolls, modifier, total = self.service.roll(expressao)
        except ValueError as error:
            await respond(interaction, str(error))
            return
        await respond(
            interaction,
            f"🎲 Dados: {', '.join(map(str, rolls))} | Bônus: {modifier:+d} | **Total: {total}**",
            ephemeral=False,
        )

    @app_commands.command(name="moeda", description="Jogue uma moeda")
    @app_commands.guild_only()
    async def coin(self, interaction: discord.Interaction):
        await respond(
            interaction,
            f"🪙 Deu **{self.service.random.choice(('cara', 'coroa'))}**!",
            ephemeral=False,
        )


async def setup(bot, container):
    await bot.add_cog(Fun(bot, container))
