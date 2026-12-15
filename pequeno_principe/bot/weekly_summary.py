import discord

from pequeno_principe.bot.message_sink import resolve_announcement_channel, send_announcement
from pequeno_principe.bot.responses import embed


class DiscordWeeklyPublisher:
    def __init__(self, bot, channels):
        self.bot, self.channels = bot, channels

    async def publish_summary(self, guild: int, lines: list[tuple[str, str]]) -> bool:
        channel = await resolve_announcement_channel(self.bot, self.channels, guild)
        if not channel:
            return False
        message = embed("Destaques da semana", title="🏆 Resumo semanal")
        for title, value in lines[:25]:
            message.add_field(
                name=title[:256], value=discord.utils.escape_markdown(value)[:1024], inline=False
            )
        return await send_announcement(channel, message)
