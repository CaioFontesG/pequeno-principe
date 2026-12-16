import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from zoneinfo import ZoneInfo

import discord
import pytest

from pequeno_principe.bot.features.birthdays import Birthdays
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


async def test_absent_member_is_not_awarded_or_announced_and_does_not_loop(tmp_path):
    db = Database(tmp_path / "test.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteBirthdays(db)
        service = BirthdayService(repo, Clock(), ZoneInfo("America/Sao_Paulo"))
        await service.set(1, 3, 28, 2)
        response = SimpleNamespace(status=404, reason="Not Found")
        guild = SimpleNamespace(
            id=1,
            get_member=Mock(return_value=None),
            fetch_member=AsyncMock(side_effect=discord.NotFound(response, "ausente")),
        )
        container = SimpleNamespace(clock=Clock(), birthdays=service, guild_settings=None)
        cog = Birthdays(SimpleNamespace(guilds=[guild]), container)
        assert await cog.next_due() == service.next_morning(tomorrow=True)
        await cog.announce()
        assert await SQLiteWalletRepository(db).balance(1, 3) == 0
        assert not await repo.awarded(1, 3, 2025)
        assert guild.fetch_member.await_count == 2
    finally:
        await db.close()


async def test_missing_channel_retries_after_30_minutes(tmp_path, monkeypatch, caplog):
    db = Database(tmp_path / "test.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteBirthdays(db)
        service = BirthdayService(repo, Clock(), ZoneInfo("America/Sao_Paulo"))
        await service.set(1, 3, 28, 2)
        guild = SimpleNamespace(id=1, get_member=Mock(return_value=object()))
        container = SimpleNamespace(clock=Clock(), birthdays=service, guild_settings=None)
        cog = Birthdays(SimpleNamespace(guilds=[guild]), container)
        resolver = AsyncMock(return_value=None)
        monkeypatch.setattr(
            "pequeno_principe.bot.features.birthdays.resolve_posting_channel", resolver
        )
        await cog.announce()
        assert await cog.next_due() == Clock().now() + timedelta(minutes=30)
        assert cog.scheduler.retry_seconds == 1800
        assert len(caplog.records) == 1
        assert not await repo.awarded(1, 3, 2025)
    finally:
        await db.close()


async def test_uncached_member_receives_gift_and_announcement(tmp_path, monkeypatch):
    db = Database(tmp_path / "test.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteBirthdays(db)
        service = BirthdayService(repo, Clock(), ZoneInfo("America/Sao_Paulo"))
        await service.set(1, 3, 28, 2)
        guild = SimpleNamespace(
            id=1,
            get_member=Mock(return_value=None),
            fetch_member=AsyncMock(
                return_value=SimpleNamespace(display_name="Pessoa", display_avatar=None)
            ),
        )
        container = SimpleNamespace(clock=Clock(), birthdays=service, guild_settings=None)
        cog = Birthdays(SimpleNamespace(guilds=[guild]), container)
        channel = SimpleNamespace(send=AsyncMock())
        monkeypatch.setattr(
            "pequeno_principe.bot.features.birthdays.resolve_posting_channel",
            AsyncMock(return_value=channel),
        )
        await cog.announce()
        guild.fetch_member.assert_awaited_once_with(3)
        assert await SQLiteWalletRepository(db).balance(1, 3) == 100
        channel.send.assert_awaited_once()
        args = channel.send.await_args.kwargs
        assert args["content"] == "@everyone"
        assert args["embed"].title == "🎂 Feliz aniversário, Pessoa!"
        assert args["allowed_mentions"].everyone is True
        assert args["allowed_mentions"].users is False
        assert await cog.next_due() == service.next_morning(tomorrow=True)
    finally:
        await db.close()
