import asyncio
import contextlib

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.duel_games import Board


class Challenge(discord.ui.View):
    def __init__(self, service, guild_id, first, second, amount, duel):
        super().__init__(timeout=120)
        self.service, self.guild_id = service, guild_id
        self.first, self.second, self.amount, self.duel = first, second, amount, duel
        self.board = Board()
        self.game_id = None
        self.started = False
        self.done = False
        self.message = None
        self.lock = asyncio.Lock()

    async def finish(self, winner, text):
        if self.game_id is not None:
            await self.service.escrows.settle(self.guild_id, self.game_id, winner)
        self.done = True
        self.stop()
        self.clear_items()
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(embed=embed(text, title="🎲 Fim de jogo"), view=self)

    async def on_timeout(self):
        async with self.lock:
            if self.done:
                return
            moves = sum(cell != 0 for cell in self.board.cells)
            winner = (self.second if moves % 2 == 0 else self.first) if moves else None
            text = (
                f"⏰ Tempo esgotado! <@{winner}> venceu."
                if winner
                else "⏰ Tempo esgotado! A aposta foi devolvida."
            )
            await self.finish(winner, text)

    @discord.ui.button(label="Aceitar", style=discord.ButtonStyle.success)
    async def accept(self, interaction, button):
        if interaction.user.id != self.second:
            return await respond(interaction, "Só a pessoa desafiada pode aceitar.")
        await interaction.response.defer()
        self.message = interaction.message
        async with self.lock:
            if self.done or self.started:
                return
            try:
                if self.amount:
                    self.game_id = await self.service.escrows.reserve(
                        self.guild_id, self.first, self.second, self.amount
                    )
            except ValueError as exc:
                await self.finish(None, f"Não deu para aceitar: {exc}")
                return
            self.started = True
            if self.duel:
                winner = self.service.winner(self.first, self.second)
                return await self.finish(
                    winner,
                    f"⚔️ A poeira baixou... <@{winner}> venceu o duelo "
                    f"e levou {self.amount * 2} moedas!",
                )
            self.render_board()
            await self.message.edit(
                embed=embed(f"🎮 Vez de <@{self.first}> (❌).", title="Jogo da velha"), view=self
            )

    @discord.ui.button(label="Recusar", style=discord.ButtonStyle.danger)
    async def decline(self, interaction, button):
        if interaction.user.id != self.second:
            return await respond(interaction, "Só a pessoa desafiada pode recusar.")
        await interaction.response.defer()
        self.message = interaction.message
        async with self.lock:
            if not self.done and not self.started:
                await self.finish(None, "Desafio recusado. Fica para a próxima! ✨")

    def render_board(self):
        self.clear_items()
        for index, cell in enumerate(self.board.cells):
            button = discord.ui.Button(
                label=("❌" if cell == 1 else "⭕" if cell == 2 else "·"),
                row=index // 3,
                disabled=bool(cell),
            )
            button.callback = self.move_callback(index)
            self.add_item(button)

    def move_callback(self, index):
        async def move(interaction):
            async with self.lock:
                if self.done:
                    return await respond(interaction, "Essa partida já terminou.")
                player = (
                    1
                    if interaction.user.id == self.first
                    else 2
                    if interaction.user.id == self.second
                    else 0
                )
                try:
                    board = self.board.play(index, player)
                except ValueError as exc:
                    return await respond(interaction, str(exc))
                await interaction.response.defer()
                self.message = interaction.message
                self.board = board
                result = board.result()
                if result is not None:
                    winner = (self.first if result == 1 else self.second) if result else None
                    text = (
                        f"🏆 <@{winner}> venceu!"
                        if winner
                        else "🤝 Empate! A aposta foi devolvida."
                    )
                    return await self.finish(winner, text)
                self.render_board()
                next_user = self.first if player == 2 else self.second
                await self.message.edit(
                    embed=embed(f"🎮 Vez de <@{next_user}>.", title="Jogo da velha"), view=self
                )

        return move


class DuelGameCommands(commands.Cog):
    def __init__(self, bot, container):
        self.service = container.duel_games

    async def challenge(self, interaction, member, amount, duel):
        try:
            self.service.validate(interaction.user.id, member.id, member.bot, amount, duel=duel)
        except ValueError as exc:
            return await respond(interaction, str(exc))
        view = Challenge(
            self.service, interaction.guild_id, interaction.user.id, member.id, amount, duel
        )
        await interaction.response.send_message(
            content=member.mention,
            embed=embed(
                f"<@{member.id}>, aceita o desafio de <@{interaction.user.id}>?\n"
                f"🪙 Aposta: {amount} por pessoa. Você tem 2 minutos!",
                title="⚔️ Duelo" if duel else "🎮 Jogo da velha",
            ),
            view=view,
            allowed_mentions=discord.AllowedMentions(
                users=[member], roles=False, everyone=False, replied_user=False
            ),
        )
        response = await interaction.original_response()
        view.message = await interaction.channel.fetch_message(response.id)

    @app_commands.command(name="velha", description="Desafie alguém para jogar da velha")
    @app_commands.guild_only()
    async def velha(
        self, interaction: discord.Interaction, fulano: discord.Member, aposta: int = 0
    ):
        await self.challenge(interaction, fulano, aposta, False)

    @app_commands.command(name="duelo", description="Desafie alguém para um duelo de sorte")
    @app_commands.guild_only()
    async def duelo(self, interaction: discord.Interaction, fulano: discord.Member, valor: int):
        await self.challenge(interaction, fulano, valor, True)


async def setup(bot, container):
    await bot.add_cog(DuelGameCommands(bot, container))
