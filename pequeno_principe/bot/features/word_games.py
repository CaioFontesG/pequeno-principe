import asyncio
import contextlib

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.word_games import WordGame, normalize


def render(game, rewarded=False, expired=False):
    if game.kind == "forca":
        drawings = ["♡♡♡♡♡♡", "♥♡♡♡♡♡", "♥♥♡♡♡♡", "♥♥♥♡♡♡", "♥♥♥♥♡♡", "♥♥♥♥♥♡", "♥♥♥♥♥♥"]
        parts = ["", "O", "O\n |", "O\n/|", "O\n/|\\", "O\n/|\\\n/", "O\n/|\\\n/ \\"]
        mask = " ".join(
            c.upper() if normalize(c) in game.letters or game.finished else "_" for c in game.word
        )
        letters = ", ".join(sorted(game.letters)).upper() or "nenhuma"
        body = (
            f"```\n +---+\n |   |\n {parts[game.errors]}\n |\n```\n{mask}\n"
            f"Erros: {drawings[game.errors]}\nLetras: {letters}"
        )
    else:
        squares = ("⬛", "🟨", "🟩")
        markers = ("-", "P", "C")
        body = (
            "5 letras, 6 tentativas\n🟩 letra certa no lugar certo, "
            "🟨 está na palavra em outro lugar, ⬛ não está.\n"
            "C = certo, P = presente, - = ausente.\n\n"
        ) + (
            "\n".join(
                f"{''.join(squares[n] for n in scores)}  "
                f"`{word.upper()} {''.join(markers[n] for n in scores)}`"
                for word, scores in game.guesses
            )
            or "Ainda não houve palpites."
        )
        keys = {}
        for word, scores in game.guesses:
            for letter, value in zip(word, scores, strict=True):
                keys[letter] = max(keys.get(letter, 0), value)
        body += "\n\nTeclado: " + (
            " ".join(f"{k.upper()}{squares[v]} `{markers[v]}`" for k, v in sorted(keys.items()))
            or "nenhuma letra usada"
        )
    if game.finished:
        body += f"\n\nA palavra era **{game.word.upper()}**."
        if game.winner:
            body += f"\n🏆 <@{game.winner}> acertou! " + (
                "Ganhou 10 moedas!" if rewarded else "Limite diário de prêmios atingido."
            )
        elif expired:
            body += "\n⏰ Partida encerrada por inatividade"
        else:
            body += "\nQue pena! As tentativas acabaram."
    else:
        body += (
            "\n\nUse `/chutar`"
            + (" ou envie uma letra aqui." if game.kind == "forca" else ".")
            + " A partida expira após 10 minutos sem jogadas."
        )
    return embed(body, title="🪢 Forca" if game.kind == "forca" else "🟩 Termo")


class ConfirmGiveUp(discord.ui.View):
    def __init__(self, cog, game, guild_id, channel_id, user_id):
        super().__init__(timeout=60)
        self.cog, self.service, self.game = cog, cog.service, game
        self.guild_id, self.channel_id, self.user_id = guild_id, channel_id, user_id

    @discord.ui.button(label="Desistir", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        if interaction.user.id != self.user_id:
            return await respond(interaction, "Essa confirmação pertence a outra pessoa.")
        if self.service.games.get(self.guild_id, self.channel_id) is not self.game:
            return await interaction.response.edit_message(
                embed=embed("Essa partida já terminou."), view=None
            )
        self.service.games.finish(self.guild_id, self.channel_id, self.game)
        self.cog.sessions[self.game][1].cancel()
        self.stop()
        await interaction.response.edit_message(
            embed=embed(f"Partida encerrada! A palavra era **{self.game.word.upper()}**."),
            view=None,
        )
        await self.cog.update_board(self.game, interaction.channel)
        self.cog.sessions.pop(self.game, None)

    @discord.ui.button(label="Continuar")
    async def cancel(self, interaction, button):
        if interaction.user.id != self.user_id:
            return await respond(interaction, "Essa confirmação pertence a outra pessoa.")
        self.stop()
        await interaction.response.edit_message(
            embed=embed("Beleza, a partida continua!"), view=None
        )


class WordGamesCog(commands.Cog):
    def __init__(self, bot, container):
        self.service = container.word_games
        self.tasks = set()
        self.sessions = {}

    async def cog_unload(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    async def update_board(self, game, channel, rewarded=False, expired=False):
        board, task = self.sessions[game]
        try:
            await board.edit(
                embed=render(game, rewarded, expired),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.NotFound:
            board = await channel.send(
                embed=render(game, rewarded, expired),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            self.sessions[game] = (board, task)

    async def expire(self, guild_id, channel_id, game, channel):
        loop = asyncio.get_running_loop()
        while True:
            deadline = self.service.games.deadline(guild_id, channel_id, game)
            if deadline is None:
                return
            await asyncio.sleep(max(0, deadline - loop.time()))
            if loop.time() < (self.service.games.deadline(guild_id, channel_id, game) or 0):
                continue
            self.service.games.finish(guild_id, channel_id, game)
            try:
                with contextlib.suppress(discord.HTTPException):
                    await self.update_board(game, channel, expired=True)
            finally:
                self.sessions.pop(game, None)
            return

    async def start_game(self, interaction, kind):
        game = self.service.start(
            interaction.guild_id, interaction.channel_id, interaction.user.id, kind, opening=True
        )
        if game is None:
            return await respond(
                interaction,
                "Já existe uma partida neste canal ou o limite de partidas foi atingido.",
            )
        try:
            await interaction.response.send_message(
                embed=render(game), allowed_mentions=discord.AllowedMentions.none()
            )
            board = await interaction.original_response()
            self.service.games.touch(
                interaction.guild_id, interaction.channel_id, game, self.service.duration
            )
            task = asyncio.create_task(
                self.expire(interaction.guild_id, interaction.channel_id, game, interaction.channel)
            )
            self.sessions[game] = (board, task)
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        except BaseException:
            self.service.games.finish(interaction.guild_id, interaction.channel_id, game)
            raise

    @app_commands.command(name="forca", description="Comece uma partida de forca no canal")
    @app_commands.guild_only()
    async def forca(self, interaction: discord.Interaction):
        await self.start_game(interaction, "forca")

    @app_commands.command(name="termo", description="Comece uma partida de termo no canal")
    @app_commands.guild_only()
    async def termo(self, interaction: discord.Interaction):
        await self.start_game(interaction, "termo")

    @app_commands.command(name="chutar", description="Dê um palpite na partida deste canal")
    @app_commands.guild_only()
    async def chutar(self, interaction: discord.Interaction, palpite: str):
        await interaction.response.defer(ephemeral=True, thinking=True)
        game = self.service.games.get(interaction.guild_id, interaction.channel_id)
        if isinstance(game, WordGame) and game not in self.sessions:
            return await respond(interaction, "Aguarde, o tabuleiro ainda está sendo publicado.")
        try:
            game, rewarded = await self.service.play(
                interaction.guild_id, interaction.channel_id, interaction.user.id, palpite
            )
        except ValueError as exc:
            return await respond(interaction, str(exc))
        if game.finished:
            self.sessions[game][1].cancel()
        try:
            await self.update_board(game, interaction.channel, rewarded)
        finally:
            if game.finished:
                self.sessions.pop(game, None)
        await respond(interaction, "Palpite registrado no tabuleiro!")

    @app_commands.command(name="desistir", description="Encerre sua partida de palavras")
    @app_commands.guild_only()
    async def desistir(self, interaction: discord.Interaction):
        game = self.service.games.get(interaction.guild_id, interaction.channel_id)
        if not isinstance(game, WordGame):
            return await respond(interaction, "Não há jogo de palavras neste canal.")
        if game not in self.sessions:
            return await respond(interaction, "Aguarde, o tabuleiro ainda está sendo publicado.")
        if game.owner != interaction.user.id and not interaction.permissions.manage_messages:
            return await respond(
                interaction, "Só quem iniciou ou quem pode gerenciar mensagens pode desistir."
            )
        await interaction.response.send_message(
            embed=embed("Quer mesmo encerrar a partida?"),
            view=ConfirmGiveUp(
                self,
                game,
                interaction.guild_id,
                interaction.channel_id,
                interaction.user.id,
            ),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_message(self, message):
        if not message.guild or message.author.bot or len(message.content.strip()) != 1:
            return
        game = self.service.games.get(message.guild.id, message.channel.id)
        if not isinstance(game, WordGame) or game.kind != "forca" or game not in self.sessions:
            return
        try:
            game, rewarded = await self.service.play(
                message.guild.id, message.channel.id, message.author.id, message.content
            )
        except ValueError:
            return
        if game.finished:
            self.sessions[game][1].cancel()
        try:
            await self.update_board(game, message.channel, rewarded)
        finally:
            if game.finished:
                self.sessions.pop(game, None)


async def setup(bot, container):
    await bot.add_cog(WordGamesCog(bot, container))
