import discord

from pequeno_principe.bot.responses import embed


class DiscordWeeklyPublisher:
    def __init__(self, bot, channels):
        self.bot, self.channels = bot, channels

    async def publish_summary(self, guild: int, lines: list[tuple[str, str]]) -> bool:
        server = self.bot.get_guild(guild)
        channel_id = await self.channels.get_channel(guild, "achievements")
        channel = server.get_channel(channel_id) if server and channel_id else None
        if not channel:
            return False
        message = embed("Destaques da semana", title="🏆 Resumo semanal")
        for title, value in lines[:25]:
            message.add_field(
                name=title[:256], value=discord.utils.escape_markdown(value)[:1024], inline=False
            )
        await channel.send(embed=message, allowed_mentions=discord.AllowedMentions.none())
        return True
