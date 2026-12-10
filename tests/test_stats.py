from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from pequeno_principe.bot.features.economy import Economy
from pequeno_principe.bot.features.stats import Stats
from pequeno_principe.domain.stats import highlights, start_day
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.stats import SQLiteStats
from pequeno_principe.services.stats import StatsService


async def test_stats_flush_checkpoints_and_announces_level():
    import asyncio

    now = datetime(2026, 1, 1, tzinfo=UTC)
    member = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(name="Planeta", get_member=lambda _: member)
    economy = Economy.__new__(Economy)
    economy.bot = SimpleNamespace(get_guild=lambda _: guild)
    economy.voice_lock = asyncio.Lock()
    economy.connected = True
    economy.checkpoint = AsyncMock()
    economy.service = SimpleNamespace(flush=AsyncMock(return_value=[(1, 2, 3)]))
    stats = Stats(
        SimpleNamespace(get_cog=lambda _: economy),
        SimpleNamespace(stats=None, clock=SimpleNamespace(now=lambda: now)),
    )
    await stats.flush(1)
    economy.checkpoint.assert_awaited_once_with(now, 1)
    member.send.assert_awaited_once()
    assert member.send.await_args.kwargs["allowed_mentions"].users is False


def test_periods_and_streak():
    assert start_day("7", date(2024, 1, 3)) == date(2023, 12, 28)
    assert highlights([("2024-01-01", 1, 0), ("2024-01-02", 0, 50), ("2024-02-01", 1, 100)]) == (
        date(2024, 2, 1),
        2,
        2,
    )
    assert highlights([]) is None


async def test_stats_isolation_ranking_and_wrapped(tmp_path):
    db = Database(tmp_path / "stats.db")
    await db.open()
    try:
        await db.migrate()
        async with db.connection() as conn:
            await conn.executemany(
                "INSERT INTO economy_days(guild_id,user_id,day,messages,voice_seconds) "
                "VALUES(?,?,?,?,?)",
                [
                    (1, 1, "2024-01-01", 3, 20),
                    (1, 1, "2024-01-02", 2, 60),
                    (1, 2, "2024-01-01", 5, 90),
                    (2, 1, "2024-01-01", 100, 100),
                ],
            )
            await conn.execute(
                "INSERT INTO quotes(guild_id,channel_id,message_id,author_id,author_name,content) "
                "VALUES(1,1,1,1,'a','b')"
            )
        service = StatsService(SQLiteStats(db), ZoneInfo("America/Fortaleza"))
        total, tops, person = await service.stats(1, 1, "ano", datetime(2024, 1, 3, tzinfo=UTC))
        assert total == (10, 170)
        assert person == (5, 80, 1, 2)
        assert [item.user_id for item in tops[0]] == [1, 2]
        summary, best, quotes = await service.wrapped(1, 1, 2024)
        assert summary[2] == person
        assert best == (date(2024, 1, 1), 1, 2)
        assert quotes == 1
    finally:
        await db.close()
