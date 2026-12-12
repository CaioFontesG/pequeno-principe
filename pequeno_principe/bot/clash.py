import discord

from pequeno_principe.bot.responses import embed
from pequeno_principe.domain.clash import ClashTournament


class DiscordClashPublisher:
    def __init__(self, bot, channels):
        self.bot, self.channels = bot, channels

    async def publish_clash(
        self, guild: int, tournament: ClashTournament, users: list[int]
    ) -> bool:
        server = self.bot.get_guild(guild)
        channel_id = await self.channels.get_channel(guild, "achievements")
        channel = server.get_channel(channel_id) if server and channel_id else None
        if not channel:
            return False
        names = ", ".join(f"<@{user}>" for user in users) if users else "ninguém inscrito ainda"
        message = embed(
            f"Data: <t:{int(tournament.starts_at.timestamp())}:F>\nInscritos: {names}"[:4096],
            title="🏆 Clash chegando!",
        )
        await channel.send(embed=message, allowed_mentions=discord.AllowedMentions.none())
        return True
