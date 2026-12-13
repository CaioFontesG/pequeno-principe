import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest

from pequeno_principe.bot.features.events import Events
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.events import SQLiteEvents
from pequeno_principe.services.events import EventService


async def test_reminder_resumes_after_second_batch_fails(tmp_path):
    db = Database(tmp_path / "events.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteEvents(db)
        now = datetime(2026, 12, 10, 12, tzinfo=UTC)
        clock = SimpleNamespace(now=lambda: now)
        event = await repo.create(1, 2, 3, "Festa", "", now + timedelta(minutes=10))
        for user in range(1, 102):
            await repo.respond(1, event.id, user, "vou", now)

        class Channel:
            def __init__(self):
                self.sent = []
                self.fail = True

            async def send(self, content, **kwargs):
                if len(self.sent) == 1 and self.fail:
                    self.fail = False
                    raise discord.HTTPException(
                        SimpleNamespace(status=500, reason="error"), "error"
                    )
                self.sent.append(content)

        channel = Channel()
        cog = object.__new__(Events)
        cog.service = EventService(repo, clock, UTC)
        cog.bot = SimpleNamespace(get_channel=lambda _: channel)
        await cog.run_due()
        await cog.run_due()
        assert not (await repo.get(1, event.id)).reminder_sent
        assert await repo.next_due() == now + timedelta(minutes=1)
        assert not await repo.due(now)
        # A changed RSVP must not reshuffle the persisted batches.
        await repo.respond(1, event.id, 1, "nao", now)
        now += timedelta(minutes=1)
        await cog.run_due()
        await cog.run_due()
        assert [len(batch.split()) for batch in channel.sent] == [50, 50, 1]
        assert (await repo.get(1, event.id)).reminder_sent
    finally:
        await db.close()


@pytest.mark.parametrize("permanent", [False, True])
async def test_failed_reminder_does_not_block_other_deadlines(tmp_path, permanent):
    db = Database(tmp_path / "events.db")
    await db.open()
    try:
        await db.migrate()
        async with db.connection() as conn:
            path = Path("pequeno_principe/infra/migrations/036_event_reminder_delivery.sql")
            sql = await asyncio.to_thread(path.read_text, encoding="utf-8")
            await conn.executescript(sql)
        repo = SQLiteEvents(db)
        now = datetime(2026, 12, 10, 12, tzinfo=UTC)
        clock = SimpleNamespace(now=lambda: now)
        first = await repo.create(1, 2, 3, "Primeiro", "", now + timedelta(seconds=30))
        second = await repo.create(1, 3, 3, "Segundo", "", now + timedelta(minutes=5))
        for item in (first, second):
            await repo.respond(1, item.id, 5, "vou", now)

        class Channel:
            def __init__(self, fail):
                self.fail = fail
                self.sent = 0

            async def send(self, *args, **kwargs):
                self.sent += 1
                if self.fail:
                    response = SimpleNamespace(status=403 if permanent else 500, reason="error")
                    error = discord.Forbidden if permanent else discord.HTTPException
                    raise error(response, "error")

        failed, good = Channel(True), Channel(False)
        cog = object.__new__(Events)
        cog.service = EventService(repo, clock, UTC)
        cog.bot = SimpleNamespace(get_channel=lambda channel_id: {2: failed, 3: good}[channel_id])
        await cog.run_due()
        assert good.sent == 1
        assert await repo.next_due() == first.starts_at
        assert not await repo.due(now)
        now = first.starts_at
        await cog.run_due()
        assert failed.sent == 1
        assert (await repo.get(1, first.id)).closed
        assert not (await repo.get(1, first.id)).reminder_sent
    finally:
        await db.close()
