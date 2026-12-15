import contextlib
from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.guide_content import permission_check
from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.fun_extra import valid_quote


class ConfirmRemove(discord.ui.View):
    def __init__(self, service, guild_id, user_id, trigger):
        super().__init__(timeout=60)
        self.service, self.guild_id, self.user_id, self.trigger = (
            service,
            guild_id,
            user_id,
            trigger,
        )

    @discord.ui.button(label="Remover", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        if interaction.user.id != self.user_id or not interaction.permissions.manage_guild:
            await respond(interaction, "Essa confirmação é de quem pediu a remoção.")
            return
        removed = await self.service.remove(self.guild_id, self.trigger)
        self.stop()
        await interaction.response.edit_message(
            embed=embed("Removido!" if removed else "Não encontrei esse gatilho."), view=None
        )

    @discord.ui.button(label="Cancelar")
    async def cancel(self, interaction, button):
        if interaction.user.id != self.user_id:
            await respond(interaction, "Essa confirmação é de outra pessoa.")
            return
        self.stop()
        await interaction.response.edit_message(
            embed=embed("Tudo certo, mantive a resposta."), view=None
        )


class GuessView(discord.ui.View):
    def __init__(self, service, message, options):
        super().__init__(timeout=90)
        self.service, self.quote, self.answered = service, message, set()
        self.message = None
        for member in options:
            button = discord.ui.Button(
                label=member.display_name[:80], style=discord.ButtonStyle.primary
            )
            button.callback = self.make_callback(member.id)
            self.add_item(button)

    def make_callback(self, author_id):
        async def callback(interaction):
            if interaction.user.id in self.answered:
                await respond(interaction, "Você já respondeu nesta rodada!")
                return
            if len(self.answered) >= 1000:
                await respond(interaction, "Esta rodada já recebeu o máximo de respostas.")
                return
            self.answered.add(interaction.user.id)
            if author_id != self.quote.author.id:
                await respond(interaction, "Não foi dessa vez! 😄")
            elif interaction.user.id == self.quote.author.id:
                await respond(
                    interaction, "Você reconheceu sua própria frase! Sem prêmio nesta rodada."
                )
            else:
                await interaction.response.defer(ephemeral=True, thinking=True)
                rewarded = await self.service.reward(interaction.guild_id, interaction.user.id)
                await respond(
                    interaction,
                    "Acertou! Você ganhou 10 moedas. 🪙"
                    if rewarded
                    else "Acertou! O prêmio está em cooldown ou você atingiu o limite diário.",
                )

        return callback

    async def on_timeout(self):
        if self.message:
            for item in self.children:
                item.disabled = True
            author = discord.utils.escape_markdown(self.quote.author.display_name)
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(
                    embed=embed(
                        f"{discord.utils.escape_markdown(self.quote.content)}\n\n"
                        f"✍️ Era **{author}**!",
                        title="Quem disse?",
                    ),
                    view=self,
                    allowed_mentions=discord.AllowedMentions.none(),
                )


class FunExtra(commands.Cog):
    autoresposta = app_commands.Group(
        name="autoresposta", description="Gerencie respostas automáticas", guild_only=True
    )
    admin = app_commands.Group(
        name="admin",
        description="Administre o servidor",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )
    admin_autoresposta = app_commands.Group(
        name="autoresposta", description="Gerencie respostas automáticas", parent=admin
    )

    def __init__(self, bot, container):
        self.bot, self.service = bot, container.fun_extra

    @commands.Cog.listener()
    async def on_message(self, message):
        if not message.guild or message.author.bot:
            return
        response = await self.service.response(
            message.guild.id, message.channel.id, message.content
        )
        if response:
            with contextlib.suppress(discord.HTTPException):
                await message.channel.send(
                    response, allowed_mentions=discord.AllowedMentions.none()
                )

    @admin_autoresposta.command(name="adicionar", description="Adicione uma resposta automática")
    @permission_check(manage_guild=True)
    async def add(self, interaction: discord.Interaction, gatilho: str, resposta: str):
        try:
            added = await self.service.add(interaction.guild_id, gatilho, resposta)
        except ValueError as exc:
            await respond(interaction, str(exc))
            return
        await respond(
            interaction,
            "Resposta adicionada!"
            if added
            else "Esse gatilho já existe ou o limite de 50 foi atingido.",
        )

    @admin_autoresposta.command(name="remover", description="Remova uma resposta automática")
    @permission_check(manage_guild=True)
    async def remove(self, interaction: discord.Interaction, gatilho: str):
        values = await self.service.list(interaction.guild_id)
        if not any(t == gatilho for t, _ in values):
            await respond(interaction, "Não encontrei esse gatilho.")
            return
        await interaction.response.send_message(
            embed=embed(f"Remover o gatilho **{discord.utils.escape_markdown(gatilho)}**?"),
            view=ConfirmRemove(self.service, interaction.guild_id, interaction.user.id, gatilho),
            ephemeral=True,
        )

    @remove.autocomplete("gatilho")
    async def trigger_autocomplete(self, interaction: discord.Interaction, current: str):
        values = await self.service.list(interaction.guild_id)
        return [
            app_commands.Choice(name=t, value=t)
            for t, _ in values
            if current.casefold() in t.casefold()
        ][:25]

    @autoresposta.command(name="listar", description="Veja as respostas automáticas")
    async def list_responses(self, interaction: discord.Interaction):
        values = await self.service.list(interaction.guild_id)
        text = (
            "\n".join(f"• {discord.utils.escape_markdown(t)}" for t, _ in values)
            or "Ainda não há gatilhos por aqui."
        )
        await respond(interaction, text, title="Respostas automáticas")

    @app_commands.command(
        name="quemdisse", description="Adivinhe quem escreveu uma mensagem antiga"
    )
    @app_commands.guild_only()
    async def who_said(self, interaction: discord.Interaction):
        channel, guild = interaction.channel, interaction.guild
        if (
            not channel.permissions_for(interaction.user).read_message_history
            or not channel.permissions_for(guild.me).read_message_history
        ):
            await respond(interaction, "Você e eu precisamos poder ler o histórico deste canal.")
            return
        if not self.service.start_game(guild.id, channel.id, interaction.user.id):
            await respond(
                interaction,
                "Calma! Espere 30 segundos para jogar de novo neste canal ou com sua conta.",
            )
            return
        await interaction.response.defer(thinking=True)
        start = max(channel.created_at.timestamp(), 1420070400)
        end = self.service.clock.now().timestamp() - 86400
        if int(start) >= int(end):
            await respond(
                interaction, "Ainda não encontrei mensagens antigas suficientes.", ephemeral=False
            )
            return
        pivot = discord.utils.time_snowflake(
            datetime.fromtimestamp(self.service.random.choice(range(int(start), int(end))), UTC)
        )
        try:
            messages = [
                m async for m in channel.history(limit=100, around=discord.Object(id=pivot))
            ]
        except discord.Forbidden, discord.HTTPException, AttributeError:
            await respond(
                interaction, "Não consegui acessar o histórico deste canal.", ephemeral=False
            )
            return
        candidates = [
            m
            for m in messages
            if m.created_at.timestamp() < end
            and not m.author.bot
            and guild.get_member(m.author.id)
            and valid_quote(m.content)
        ]
        if not candidates:
            await respond(
                interaction,
                "Não achei uma frase adequada por aqui. Tente de novo!",
                ephemeral=False,
            )
            return
        quote = self.service.random.choice(candidates)
        others = [
            m
            for m in guild.members
            if not m.bot
            and m.id != quote.author.id
            and channel.permissions_for(m).view_channel
            and channel.permissions_for(m).read_message_history
        ]
        if not others:
            await respond(
                interaction,
                "Preciso de pelo menos duas pessoas com acesso ao canal para brincar.",
                ephemeral=False,
            )
            return
        options = [guild.get_member(quote.author.id)]
        for _ in range(min(3, len(others))):
            member = self.service.random.choice(others)
            others.remove(member)
            options.append(member)
        for index in range(len(options) - 1, 0, -1):
            other = self.service.random.choice(range(index + 1))
            options[index], options[other] = options[other], options[index]
        view = GuessView(self.service, quote, options)
        view.message = await interaction.followup.send(
            embed=embed(discord.utils.escape_markdown(quote.content), title="🤔 Quem disse?"),
            view=view,
            allowed_mentions=discord.AllowedMentions.none(),
            wait=True,
        )


async def setup(bot, container):
    await bot.add_cog(FunExtra(bot, container))
