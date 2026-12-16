from pequeno_principe.bot.community_cards import clash_card
from pequeno_principe.bot.message_sink import resolve_announcement_channel, send_announcement
from pequeno_principe.bot.responses import render_card
from pequeno_principe.domain.clash import ClashTournament


class DiscordClashPublisher:
    def __init__(self, bot, channels):
        self.bot, self.channels = bot, channels

    async def publish_clash(
        self, guild: int, tournament: ClashTournament, users: list[int]
    ) -> bool:
        channel = await resolve_announcement_channel(self.bot, self.channels, guild)
        if not channel:
            return False
        message = render_card(clash_card(tournament, users))
        return await send_announcement(channel, message)
