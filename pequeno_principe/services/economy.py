import asyncio
import logging
from collections import OrderedDict
from datetime import UTC, datetime, time, timedelta

from pequeno_principe.domain.economy import MESSAGE_COOLDOWN_SECONDS
from pequeno_principe.ports.economy import EconomyRepository

logger = logging.getLogger(__name__)


class EconomyService:
    def __init__(self, repository: EconomyRepository, timezone):
        self.repository, self.timezone = repository, timezone
        self.pending = {}
        self.cooldowns = OrderedDict()
        self.lock = asyncio.Lock()

    def day(self, now):
        return now.astimezone(self.timezone).date().isoformat()

    async def message(self, guild, user, now):
        async with self.lock:
            key = (guild, user)
            cutoff = now.timestamp() - MESSAGE_COOLDOWN_SECONDS
            while self.cooldowns and next(iter(self.cooldowns.values())) <= cutoff:
                self.cooldowns.popitem(last=False)
            rewarded = key not in self.cooldowns and len(self.cooldowns) < 10000
            if rewarded:
                self.cooldowns[key] = now.timestamp()
            self._add(guild, user, self.day(now), 1, int(rewarded), 0, 0)
            if len(self.pending) >= 5000:
                return await self._try_flush()
            return []

    def _add(self, guild, user, day, messages, rewarded, seconds, eligible):
        key = (guild, user, day)
        row = self.pending.setdefault(key, [0, 0, 0, 0])
        for i, value in enumerate((messages, rewarded, seconds, eligible)):
            row[i] += value

    async def voice(self, guild, user, start, end, eligible):
        async with self.lock:
            while start < end:
                local_day = start.astimezone(self.timezone).date()
                boundary = datetime.combine(
                    local_day + timedelta(days=1), time.min, self.timezone
                ).astimezone(UTC)
                stop = min(end, boundary)
                seconds = int((stop - start).total_seconds())
                if seconds:
                    self._add(
                        guild,
                        user,
                        local_day.isoformat(),
                        0,
                        0,
                        seconds,
                        seconds if eligible else 0,
                    )
                start = stop
            if len(self.pending) >= 5000:
                return await self._try_flush()
            return []

    async def _try_flush(self):
        try:
            return await self._flush()
        except Exception:
            logger.exception("Falha ao gravar economia; dados permanecem pendentes")
            return []

    async def _flush(self):
        if not self.pending:
            return []
        rows = [(*key, *values) for key, values in self.pending.items()]
        result = await self.repository.apply(rows)
        self.pending.clear()
        return result

    async def flush(self):
        async with self.lock:
            return await self._flush()

    async def daily(self, guild, user, now):
        return await self.repository.daily(guild, user, self.day(now))

    async def ranking(self, guild, kind, now):
        today = now.astimezone(self.timezone).date()
        monday = today - timedelta(days=today.weekday())
        return await self.repository.ranking(guild, kind, monday.isoformat())

    async def get_profile(self, guild_id, user_id):
        return await self.repository.profile(guild_id, user_id)
