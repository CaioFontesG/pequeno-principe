from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pequeno_principe.domain.birthdays import Birthday, validate_date
from pequeno_principe.ports.birthdays import BirthdayRepository
from pequeno_principe.ports.core import Clock

GIFT = 100


class BirthdayService:
    def __init__(self, repository: BirthdayRepository, clock: Clock, timezone: ZoneInfo):
        self.repository = repository
        self.clock = clock
        self.timezone = timezone

    async def set(self, guild_id: int, user_id: int, day: int, month: int) -> None:
        validate_date(day, month)
        await self.repository.set(Birthday(guild_id, user_id, day, month))

    async def upcoming(self, guild_id: int) -> list[tuple[date, Birthday]]:
        today = self.clock.now().astimezone(self.timezone).date()
        result = []
        for birthday in await self.repository.list(guild_id):
            occurrence = birthday.occurrence(today.year)
            if occurrence < today:
                occurrence = birthday.occurrence(today.year + 1)
            result.append((occurrence, birthday))
        return sorted(result, key=lambda item: (item[0], item[1].user_id))

    async def pending(self, guild_id: int) -> list[Birthday]:
        today = self.clock.now().astimezone(self.timezone).date()
        return [
            b
            for b in await self.repository.list(guild_id)
            if b.occurrence(today.year) == today
            and not await self.repository.awarded(guild_id, b.user_id, today.year)
        ]

    def next_morning(self, *, tomorrow: bool = False) -> datetime:
        today = self.clock.now().astimezone(self.timezone).date()
        return datetime.combine(
            today + timedelta(days=int(tomorrow)), time(9), self.timezone
        ).astimezone(UTC)

    async def remove_birthday(self, guild_id, user_id):
        return await self.repository.remove(guild_id, user_id)

    async def award_birthday_gift(self, birthday, year, amount):
        return await self.repository.award(birthday, year, amount)
