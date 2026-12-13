import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.game_following import MAX_MESSAGE, normalize_name


@app_commands.guild_only()
class GameFollowing(
    commands.GroupCog, group_name="jogo", group_description="Encontre companhia para jogar"
):
    def __init__(self, bot, container):
        self.service = container.game_following
        self.deals = getattr(container, "deals", None)

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        await self.service.remove_member_follows(member.guild.id, member.id)

    async def autocomplete(self, interaction: discord.Interaction, current: str):
        try:
            key = normalize_name(current)[0] if current.strip() else ""
        except ValueError:
            return []
        games = await self.service.list_followed_games(interaction.guild_id)
        return [
            app_commands.Choice(name=name, value=name)
            for game_key, name, _ in games
            if key in game_key
        ][:25]

    async def followed_autocomplete(self, interaction: discord.Interaction, current: str):
        try:
            search = normalize_name(current)[0] if current.strip() else ""
        except ValueError:
            return []
        games = await self.service.list_followed_games(interaction.guild_id)
        result = []
        for key, name, _ in games:
            if search not in key:
                continue
            followers = await self.service.list_followers(interaction.guild_id, key)
            if interaction.user.id in followers:
                result.append(app_commands.Choice(name=name, value=name))
                if len(result) == 25:
                    break
        return result

    @app_commands.command(name="seguir", description="Receba chamados para um jogo")
    @app_commands.autocomplete(nome=autocomplete)
    async def follow(self, interaction: discord.Interaction, nome: str):
        await interaction.response.defer(ephemeral=True)
        try:
            result = await self.service.follow(interaction.guild_id, interaction.user.id, nome)
        except ValueError as exc:
            return await respond(interaction, str(exc))
        await respond(
            interaction,
            {
                "ok": "Fechado! Você está seguindo esse jogo. 🎮"
                + (
                    " Se entrar em promoção, aviso por DM (desligue em /jogo promocoes)."
                    if self.deals
                    else ""
                ),
                "already": "Você já segue esse jogo!",
                "games_limit": "Este servidor chegou ao limite de 100 jogos.",
                "followers_limit": "Esse jogo chegou ao limite de 100 seguidores.",
            }[result],
        )

    @app_commands.command(
        name="promocoes",
        description="Ligue ou desligue avisos por DM de jogos seguidos em promoção",
    )
    @app_commands.describe(avisar="Receber avisos por DM neste servidor")
    async def promotions(self, interaction: discord.Interaction, avisar: bool):
        await interaction.response.defer(ephemeral=True)
        if self.deals is None:
            return await respond(
                interaction, "O aviso de promoções não está configurado neste bot."
            )
        await self.deals.set_alerts(interaction.guild_id, interaction.user.id, avisar)
        message = "Avisos de promoções ativados!" if avisar else "Avisos de promoções desativados!"
        await respond(interaction, message)

    @app_commands.command(name="deixar", description="Deixe de seguir um jogo")
    @app_commands.autocomplete(nome=followed_autocomplete)
    async def leave(self, interaction: discord.Interaction, nome: str):
        await interaction.response.defer(ephemeral=True)
        try:
            removed = await self.service.leave(interaction.guild_id, interaction.user.id, nome)
        except ValueError as exc:
            return await respond(interaction, str(exc))
        await respond(
            interaction,
            "Pronto, você deixou de seguir!" if removed else "Você não segue esse jogo.",
        )

    @app_commands.command(name="lista", description="Veja os jogos deste servidor")
    async def list_games(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        games = await self.service.list_followed_games(interaction.guild_id)
        lines = [
            f"• {discord.utils.escape_markdown(name)} — {count} seguidores"
            for _, name, count in games
        ]
        # Keep the embed comfortably within Discord's description limit.
        pages = []
        for line in lines:
            if not pages or len(pages[-1]) + len(line) + 1 > 3500:
                pages.append(line)
            else:
                pages[-1] += "\n" + line
        for page in pages or ["Ainda não tem jogos por aqui. Use /jogo seguir para começar!"]:
            await respond(interaction, page, title="Jogos do servidor 🎮")

    @app_commands.command(name="bora", description="Chame os seguidores de um jogo")
    @app_commands.autocomplete(nome=autocomplete)
    async def call(self, interaction: discord.Interaction, nome: str, mensagem: str = ""):
        await interaction.response.defer(ephemeral=True)
        try:
            key, _ = normalize_name(nome)
        except ValueError as exc:
            return await respond(interaction, str(exc))
        if len(mensagem) > MAX_MESSAGE:
            return await respond(interaction, "A mensagem pode ter até 500 caracteres.")
        games = await self.service.list_followed_games(interaction.guild_id)
        name = next((n for k, n, _ in games if k == key), None)
        if name is None:
            return await respond(interaction, "Ainda não conheço esse jogo. Siga ele primeiro!")
        followers = []
        for user_id in await self.service.list_followers(interaction.guild_id, key):
            member = interaction.guild.get_member(user_id)
            if member is None:
                try:
                    member = await interaction.guild.fetch_member(user_id)
                except discord.NotFound:
                    await self.service.remove_member_follows(interaction.guild_id, user_id)
                    continue
            if user_id != interaction.user.id:
                followers.append(user_id)
        if not followers:
            return await respond(interaction, "Ainda não há outras pessoas seguindo esse jogo.")
        wait = await self.service.claim(interaction.guild_id, interaction.user.id, nome)
        if wait:
            return await respond(
                interaction,
                f"Calma! Tente de novo em {wait} segundos."
                if wait > 0
                else "Esse jogo não está mais disponível.",
            )
        chunks = []
        for user_id in followers:
            mention = f"<@{user_id}>"
            if not chunks or len(chunks[-1]) + len(mention) + 1 > 2000:
                chunks.append(mention)
            else:
                chunks[-1] += " " + mention
        safe_name = discord.utils.escape_mentions(discord.utils.escape_markdown(name))
        safe_message = discord.utils.escape_mentions(mensagem)
        for index, chunk in enumerate(chunks):
            await interaction.channel.send(
                content=chunk,
                embed=embed(
                    f"{safe_message}" if safe_message else "Partiu jogar?",
                    title=f"Bora jogar {safe_name}! 🎮",
                )
                if index == 0
                else None,
                allowed_mentions=discord.AllowedMentions(
                    users=[discord.Object(id=i) for i in followers],
                    roles=False,
                    everyone=False,
                    replied_user=False,
                ),
            )
        await respond(interaction, f"Chamei {len(followers)} pessoa(s). Boa partida! 🎮")


async def setup(bot, container):
    await bot.add_cog(GameFollowing(bot, container))
