from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from pequeno_principe.domain.economy import level
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.economy import SQLiteEconomyRepository
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.economy import EconomyService


def test_levels():
    assert [level(xp) for xp in (0, 99, 100, 399, 400)] == [0, 0, 1, 1, 2]


async def test_rewards_daily_and_history(tmp_path):
    db = Database(tmp_path / "economy.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteEconomyRepository(db)
        service = EconomyService(repo, ZoneInfo("America/Sao_Paulo"))
        now = datetime(2026, 1, 2, 2, 59, tzinfo=UTC)
        await service.message(1, 2, now)
        await service.message(1, 2, now + timedelta(seconds=1))
        await service.message(2, 2, now)
        await service.voice(1, 2, now, now + timedelta(seconds=120), False)
        await service.voice(1, 2, now, now + timedelta(seconds=120), True)
        await service.flush()
        assert await SQLiteWalletRepository(db).balance(1, 2) == 4
        assert await repo.profile(1, 2) == (14, 0)
        async with (
            db.connection() as conn,
            conn.execute(
                "SELECT day, messages, voice_seconds FROM economy_days "
                "WHERE guild_id=1 ORDER BY day"
            ) as cursor,
        ):
            assert await cursor.fetchall() == [("2026-01-01", 2, 120), ("2026-01-02", 0, 120)]
        assert await service.daily(1, 2, now) == (True, 1, 100)
        assert await service.daily(1, 2, now) == (False, 1, 0)
        assert await service.daily(1, 2, now + timedelta(days=1)) == (True, 2, 110)
        assert await service.daily(1, 2, now + timedelta(days=3)) == (True, 1, 100)
        assert await SQLiteWalletRepository(db).balance(2, 2) == 2
    finally:
        await db.close()
