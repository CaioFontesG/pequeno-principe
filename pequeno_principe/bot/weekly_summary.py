from datetime import UTC, datetime

from pequeno_principe.bot.community_cards import weekly_card
from pequeno_principe.bot.message_sink import resolve_announcement_channel, send_announcement
from pequeno_principe.bot.responses import render_card


class DiscordWeeklyPublisher:
    def __init__(self, bot, channels):
        self.bot, self.channels = bot, channels

    async def publish_summary(self, guild: int, lines: list[tuple[str, str]]) -> bool:
        channel = await resolve_announcement_channel(self.bot, self.channels, guild)
        if not channel:
            return False
        message = render_card(weekly_card(lines, datetime.now(UTC)))
        return await send_announcement(channel, message)
