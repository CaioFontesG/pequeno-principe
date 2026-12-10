import asyncio
import contextlib
import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, respond

logger = logging.getLogger(__name__)


class TriviaView(discord.ui.View):
    def __init__(self, service, guild_id, channel_id, game, random):
        super().__init__(timeout=None)
        self.service, self.guild_id, self.channel_id, self.game = (
            service,
            guild_id,
            channel_id,
            game,
        )
        self.deadline = time.monotonic() + 60
        self.message = None
        options = list(enumerate(game.question.answers))
        while options:
            index, answer = random.choice(options)
            options.remove((index, answer))
            button = discord.ui.Button(label=answer, style=discord.ButtonStyle.primary)
            button.callback = self.callback_for(index)
            self.add_item(button)

    def callback_for(self, index):
        async def callback(interaction):
            if time.monotonic() >= self.deadline or self.game.finished:
                await respond(interaction, "Essa rodada já terminou!")
            elif self.game.play(interaction.user.id, index):
                await respond(interaction, "Resposta anotada! Aguarde o resultado. 🤞")
            else:
                await respond(interaction, "Você já respondeu ou a rodada está lotada.")

        return callback

    async def on_timeout(self):
        self.stop()
        winners, rewarded = await self.service.finish(self.guild_id, self.channel_id, self.game)
        names = ", ".join(f"<@{user}>" for user in winners[:50]) or "Ninguém desta vez!"
        if len(winners) > 50:
            names += f" e mais {len(winners) - 50} pessoa(s)"
        correct = discord.utils.escape_markdown(self.game.question.answers[0])
        text = (
            f"✅ Resposta: **{correct}**\n🏆 Acertaram: {names}\n"
            f"🪙 {len(rewarded)} pessoa(s) receberam 10 moedas. Limite: 10 prêmios por dia; "
            "quem criou a pergunta não ganha prêmio nela."
        )
        for child in self.children:
            child.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(
                    embed=embed(text, title="🎉 Resultado da trivia"),
                    view=self,
                    allowed_mentions=discord.AllowedMentions.none(),
                )


class ConfirmRemove(discord.ui.View):
    def __init__(self, service, guild_id, user_id, question_id):
        super().__init__(timeout=60)
        self.service, self.guild_id, self.user_id, self.question_id = (
            service,
            guild_id,
            user_id,
            question_id,
        )

    @discord.ui.button(label="Remover", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        if interaction.user.id != self.user_id:
            return await respond(interaction, "Essa confirmação pertence a outra pessoa.")
        removed = await self.service.repository.remove(
            self.guild_id, self.question_id, self.user_id, interaction.permissions.manage_guild
        )
        self.stop()
        await interaction.response.edit_message(
            embed=embed(
                "Pergunta removida!" if removed else "Pergunta não encontrada ou sem permissão."
            ),
            view=None,
        )

    @discord.ui.button(label="Cancelar")
    async def cancel(self, interaction, button):
        if interaction.user.id != self.user_id:
            return await respond(interaction, "Essa confirmação pertence a outra pessoa.")
        self.stop()
        await interaction.response.edit_message(
            embed=embed("Tudo certo, mantive a pergunta."), view=None
        )


class Trivia(commands.Cog):
    trivia = app_commands.Group(
        name="trivia", description="Brinque de perguntas e respostas", guild_only=True
    )

    def __init__(self, bot, container):
        self.service = container.trivia
        self.random = container.random
        self.tasks = set()

    async def cog_unload(self):
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    @trivia.command(name="jogar", description="Comece uma rodada de trivia neste canal")
    async def play(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        game = await self.service.new_game(interaction.guild_id, interaction.channel_id)
        if game is None:
            return await respond(
                interaction,
                "Já existe uma partida neste canal ou o limite de partidas foi atingido.",
                ephemeral=False,
            )
        view = TriviaView(
            self.service, interaction.guild_id, interaction.channel_id, game, self.random
        )
        try:
            view.message = await interaction.followup.send(
                embed=embed(
                    discord.utils.escape_markdown(game.question.text)
                    + "\n\nEscolha uma resposta em até 60 segundos!",
                    title="🧠 Trivia",
                ),
                view=view,
                allowed_mentions=discord.AllowedMentions.none(),
                wait=True,
            )
            task = asyncio.create_task(self.end_round(view))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        except Exception:
            self.service.games.finish(interaction.guild_id, interaction.channel_id, game)
            view.stop()
            raise

    async def end_round(self, view):
        try:
            await asyncio.sleep(max(0, view.deadline - time.monotonic()))
            await view.on_timeout()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Falha ao encerrar rodada de trivia")
        finally:
            self.service.games.finish(view.guild_id, view.channel_id, view.game)
            view.stop()

    @trivia.command(name="adicionar", description="Adicione uma pergunta deste servidor")
    async def add(
        self,
        interaction: discord.Interaction,
        pergunta: str,
        correta: str,
        errada1: str,
        errada2: str,
        errada3: str,
    ):
        try:
            question_id = await self.service.add(
                interaction.guild_id,
                interaction.user.id,
                [pergunta, correta, errada1, errada2, errada3],
            )
        except ValueError as exc:
            return await respond(interaction, str(exc))
        await respond(interaction, f"Pergunta adicionada! Código: {question_id}.")

    @trivia.command(name="remover", description="Remova uma pergunta deste servidor")
    async def remove(self, interaction: discord.Interaction, pergunta: str):
        try:
            question_id = int(pergunta)
        except ValueError:
            return await respond(interaction, "Escolha uma pergunta da lista.")
        rows = await self.service.repository.list_owned(
            interaction.guild_id, interaction.user.id, interaction.permissions.manage_guild
        )
        selected = next((text for identifier, text in rows if identifier == question_id), None)
        if selected is None:
            return await respond(interaction, "Pergunta não encontrada ou sem permissão.")
        await interaction.response.send_message(
            embed=embed(f"Remover **{discord.utils.escape_markdown(selected)}**?"),
            view=ConfirmRemove(
                self.service, interaction.guild_id, interaction.user.id, question_id
            ),
            ephemeral=True,
        )

    @remove.autocomplete("pergunta")
    async def autocomplete(self, interaction: discord.Interaction, current: str):
        rows = await self.service.repository.list_owned(
            interaction.guild_id, interaction.user.id, interaction.permissions.manage_guild
        )
        return [
            app_commands.Choice(name=f"{identifier}: {text}"[:100], value=str(identifier))
            for identifier, text in rows
            if current.casefold() in text.casefold() or current == str(identifier)
        ][:25]


async def setup(bot, container):
    await bot.add_cog(Trivia(bot, container))
