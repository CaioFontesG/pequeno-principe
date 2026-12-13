import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from discord import Forbidden

from pequeno_principe.bot.features.reminders import Reminders
from pequeno_principe.domain.reminders import parse_duration
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.reminders import SQLiteReminders
from pequeno_principe.services.reminders import ReminderService


@pytest.mark.parametrize(
    ("value", "minutes"),
    [("10m", 10), ("2h30m", 150), ("1d12h", 2160), ("90min", 90), ("365d", 525600)],
)
def test_duration(value, minutes):
    assert parse_duration(value) == timedelta(minutes=minutes)


@pytest.mark.parametrize("value", ["", "0m", "366d", "1h lixo", "-1m", "1.5h"])
def test_invalid_duration(value):
    with pytest.raises(ValueError):
        parse_duration(value)


async def test_persistence_isolation_and_atomic_limit(tmp_path):
    class Clock:
        def now(self):
            return datetime(2026, 1, 1, tzinfo=UTC)

    db = Database(tmp_path / "reminders.db")
    await db.open()
    await db.migrate()
    repo = SQLiteReminders(db)
    service = ReminderService(repo, Clock())
    first = await service.create(1, 10, 100, "1m", "beber água")
    await service.create(2, 20, 100, "1m", "outro servidor")
    assert not await repo.cancel(2, 100, first.id)
    assert not await repo.cancel(1, 101, first.id)
    results = await asyncio.gather(
        *(service.create(1, 10, 100, "2h", "teste") for _ in range(21)), return_exceptions=True
    )
    assert sum(isinstance(result, ValueError) for result in results) == 2
    assert len(await repo.list(1, 100)) == 20
    await db.close()
    await db.open()
    assert await repo.next_due() == first.due_at
    assert first in await repo.due(first.due_at + timedelta(days=1))
    assert await repo.cancel(1, 100, first.id)
    assert first not in await repo.due(first.due_at)
    await db.close()


async def test_text_limits():
    class Clock:
        def now(self):
            return datetime.now(UTC)

    service = ReminderService(None, Clock())
    for text in (" ", "x" * 501):
        with pytest.raises(ValueError):
            await service.create(1, 2, 3, "1m", text)


async def test_delivery_fallback_and_welcome(tmp_path):
    from types import SimpleNamespace

    class Clock:
        def now(self):
            return datetime(2026, 1, 1, tzinfo=UTC)

    class Destination:
        def __init__(self, fail=False):
            self.fail, self.sent = fail, []
            self.guild = SimpleNamespace(id=1)

        async def send(self, *args, **kwargs):
            if self.fail:
                response = SimpleNamespace(status=403, reason="Forbidden")
                raise Forbidden(response, "no access")
            self.sent.append((args, kwargs))

    channel, dm = Destination(), Destination()
    bot = SimpleNamespace(get_channel=lambda _: channel, get_user=lambda _: dm)
    db = Database(tmp_path / "delivery.db")
    await db.open()
    await db.migrate()
    repo = SQLiteReminders(db)
    clock = Clock()
    service = ReminderService(repo, clock)
    await repo.create(1, 2, 3, "@everyone <@4>", clock.now(), 20)
    container = SimpleNamespace(reminders=service, clock=clock, guide=None)
    cog = Reminders(bot, container)
    await cog.run_due()
    assert len(dm.sent) == 1
    assert not channel.sent
    assert dm.sent[0][1]["allowed_mentions"].users is False
    assert not await repo.list(1, 3)
    await cog.run_due()
    assert len(dm.sent) == 1
    dm.fail = True
    await repo.create(1, 2, 3, "teste", clock.now(), 20)
    await cog.run_due()
    assert "Não consegui enviar" in channel.sent[0][0][0]
    assert channel.sent[0][1]["allowed_mentions"].users[0].id == 3
    await db.close()


async def test_failures_are_isolated_and_bounded(tmp_path):
    from types import SimpleNamespace

    from discord import HTTPException

    class Clock:
        current = datetime(2026, 1, 1, tzinfo=UTC)

        def now(self):
            return self.current

    class Destination:
        guild = SimpleNamespace(id=1)

        def __init__(self, status):
            self.status = status
            self.sent = 0

        async def send(self, *args, **kwargs):
            if self.status:
                response = SimpleNamespace(status=self.status, reason="error")
                error = Forbidden if self.status == 403 else HTTPException
                raise error(response, "error")
            self.sent += 1

    clock = Clock()
    db = Database(tmp_path / "retry.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteReminders(db)
        temporary, permanent, good = Destination(500), Destination(403), Destination(0)
        bot = SimpleNamespace(
            get_channel=lambda cid: {1: temporary, 2: permanent, 3: good}[cid],
            get_user=lambda uid: {1: temporary, 2: permanent, 3: good}[uid],
        )
        for number in (1, 2, 3):
            await repo.create(1, number, number, "teste", clock.now(), 20)
        cog = Reminders(
            bot, SimpleNamespace(reminders=ReminderService(repo, clock), clock=clock, guide=None)
        )
        await cog.run_due()
        assert good.sent == 1
        assert not await repo.list(1, 2)
        assert await repo.next_due() == clock.now() + timedelta(minutes=5)
        assert not await repo.due(clock.now())
        for _ in range(4):
            clock.current += timedelta(minutes=5)
            await cog.run_due()
        assert not await repo.list(1, 1)
        assert await repo.next_due() is None
    finally:
        await db.close()
