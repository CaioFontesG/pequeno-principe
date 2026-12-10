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

    channel, dm = Destination(True), Destination()
    bot = SimpleNamespace(get_channel=lambda _: channel, get_user=lambda _: dm)
    db = Database(tmp_path / "delivery.db")
    await db.open()
    await db.migrate()
    repo = SQLiteReminders(db)
    clock = Clock()
    service = ReminderService(repo, clock)
    await repo.create(1, 2, 3, "@everyone <@4>", clock.now(), 20)
    container = SimpleNamespace(reminders=service, clock=clock)
    cog = Reminders(bot, container)
    await cog.run_due()
    assert len(dm.sent) == 1
    assert dm.sent[0][1]["allowed_mentions"].users is False
    assert not await repo.list(1, 3)
    await cog.run_due()
    assert len(dm.sent) == 1
    await db.close()
