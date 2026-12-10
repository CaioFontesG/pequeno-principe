from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from pequeno_principe.bot.features.economy import Economy
from pequeno_principe.domain.economy import level
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.economy import SQLiteEconomyRepository
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.economy import EconomyService


async def test_failed_automatic_flush_keeps_voice_without_counting_it_twice(caplog):
    repo = SimpleNamespace(apply=AsyncMock(side_effect=[RuntimeError("busy"), []]))
    service = EconomyService(repo, UTC)
    service.pending = {(1, user, "2026-01-01"): [1, 0, 0, 0] for user in range(5000)}
    start = datetime(2026, 1, 1, tzinfo=UTC)
    cog = Economy.__new__(Economy)
    cog.service = service
    cog.sessions = {(2, 1): (start, True, 3)}

    await cog.checkpoint(start + timedelta(seconds=10))
    assert cog.sessions[(2, 1)][0] == start + timedelta(seconds=10)
    assert service.pending[(2, 1, "2026-01-01")] == [0, 0, 10, 10]
    await service.flush()
    assert not service.pending
    assert "dados permanecem pendentes" in caplog.text


async def test_periodic_flush_retries_after_failure(caplog):
    import asyncio

    repo = SimpleNamespace(apply=AsyncMock(side_effect=[RuntimeError("busy"), []]))
    service = EconomyService(repo, UTC)
    await service.message(1, 2, datetime(2026, 1, 1, tzinfo=UTC))
    cog = Economy.__new__(Economy)
    cog.service = service
    cog.voice_lock = asyncio.Lock()
    cog.connected = False
    await Economy.flush_loop.coro(cog)
    assert service.pending
    await Economy.flush_loop.coro(cog)
    assert not service.pending
    assert repo.apply.await_count == 2
    assert "Falha no processamento periódico" in caplog.text


async def test_disconnect_keeps_pending_when_flush_fails(caplog):
    import asyncio

    cog = Economy.__new__(Economy)
    cog.voice_lock = asyncio.Lock()
    cog.connected = True
    cog.sessions = {}
    cog.service = SimpleNamespace(flush=AsyncMock(side_effect=RuntimeError("busy")))
    await cog.on_disconnect()
    assert not cog.connected
    assert "Falha ao gravar economia na desconexão" in caplog.text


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
