from pequeno_principe.domain.stats import highlights, start_day
from pequeno_principe.ports.stats import StatsReader


class StatsService:
    def __init__(self, reader: StatsReader, timezone):
        self.reader = reader
        self.timezone = timezone

    async def stats(self, guild_id, user_id, period, now):
        today = now.astimezone(self.timezone).date()
        start = start_day(period, today)
        return await self.reader.summary(
            guild_id, start.isoformat() if start else None, today.isoformat(), user_id
        )

    async def wrapped(self, guild_id, user_id, year):
        start, end = f"{year:04d}-01-01", f"{year:04d}-12-31"
        summary = await self.reader.summary(guild_id, start, end, user_id)
        days = await self.reader.days(guild_id, user_id, start, end)
        return summary, highlights(days), await self.reader.quotes(guild_id, user_id)
