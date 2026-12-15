from pequeno_principe.bot.message_sink import resolve_announcement_channel, send_announcement
from pequeno_principe.bot.responses import embed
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
        names = ", ".join(f"<@{user}>" for user in users) if users else "ninguém inscrito ainda"
        message = embed(
            f"Data: <t:{int(tournament.starts_at.timestamp())}:F>\nInscritos: {names}"[:4096],
            title="🏆 Clash chegando!",
        )
        return await send_announcement(channel, message)
