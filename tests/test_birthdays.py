import asyncio
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from pequeno_principe.domain.birthdays import Birthday, validate_date
from pequeno_principe.infra.birthdays import SQLiteBirthdays
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.birthdays import BirthdayService
from pequeno_principe.services.scheduler import Scheduler


class Clock:
    def now(self):
        return datetime(2025, 2, 28, 13, tzinfo=UTC)


async def test_birthdays_atomic_and_guild_isolation(tmp_path):
    db = Database(tmp_path / "test.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteBirthdays(db)
        service = BirthdayService(repo, Clock(), ZoneInfo("America/Sao_Paulo"))
        await service.set(1, 3, 29, 2)
        await service.set(2, 3, 1, 3)
        assert [b.user_id for b in await service.pending(1)] == [3]
        assert await service.pending(2) == []
        b = Birthday(1, 3, 29, 2)
        assert await repo.award(b, 2025, 100)
        assert not await repo.award(b, 2025, 100)
        assert await SQLiteWalletRepository(db).balance(1, 3) == 100
        assert await service.pending(1) == []
        assert (await service.upcoming(1))[0][0].isoformat() == "2025-02-28"
        with pytest.raises(ValueError):
            validate_date(30, 2)
    finally:
        await db.close()


async def test_scheduler_retries_and_wakes():
    calls = 0
    ran = asyncio.Event()

    async def next_due():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("temporary")
        return Clock().now() if calls == 2 else None

    async def run_due():
        ran.set()

    scheduler = Scheduler(Clock(), next_due, run_due, retry_seconds=0.01)
    task = asyncio.create_task(scheduler.run())
    try:
        await asyncio.wait_for(ran.wait(), 1)
        scheduler.wake()
        await asyncio.sleep(0.01)
        assert calls >= 3
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
