from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from pequeno_principe.domain.events import parse_event_date
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.events import SQLiteEvents
from pequeno_principe.services.events import EventService

ZONE = ZoneInfo("America/Fortaleza")
NOW = datetime(2026, 12, 10, 12, tzinfo=ZONE)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("hoje 21h", (2026, 12, 10, 21, 0)),
        ("amanhã 19h", (2026, 12, 11, 19, 0)),
        ("sexta 21h", (2026, 12, 11, 21, 0)),
        ("sábado às 20:30", (2026, 12, 12, 20, 30)),
        ("quinta 10h", (2026, 12, 17, 10, 0)),
        ("25/12 20:00", (2026, 12, 25, 20, 0)),
        ("01/01 20h", (2027, 1, 1, 20, 0)),
        ("25/12/2027 20h", (2027, 12, 25, 20, 0)),
    ],
)
def test_parse(text, expected):
    assert parse_event_date(text, NOW) == datetime(*expected, tzinfo=ZONE).astimezone(UTC)


@pytest.mark.parametrize(
    "text",
    [
        "hoje 10h",
        "ontem 20h",
        "32/12 20h",
        "amanhã 25h",
        "amanhã 20:99",
        "25/12/2020 20h",
        "amanhã",
        "",
    ],
)
def test_invalid_date(text):
    with pytest.raises(ValueError, match="Tente"):
        parse_event_date(text, NOW)


async def test_events_persist_and_are_isolated(tmp_path):
    db = Database(tmp_path / "events.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteEvents(db)

        class Clock:
            def now(self):
                return NOW.astimezone(UTC)

        service = EventService(repo, Clock(), ZONE)
        event = await service.create(1, 2, 3, "Festa", "hoje 21h", "")
        assert await repo.get(2, event.id) is None
        assert not await repo.respond(2, event.id, 4, "vou", service.clock.now())
        assert await repo.respond(1, event.id, 4, "vou", service.clock.now())
        assert await repo.respond(1, event.id, 4, "talvez", service.clock.now())
        assert (await repo.responses(1, event.id))["talvez"] == [4]
        assert not await repo.cancel(1, event.id, 4, False)
        assert await repo.mark_reminded(1, event.id)
        assert not await repo.mark_reminded(1, event.id)
        assert (await repo.get(1, event.id)).reminder_sent
        assert await repo.cancel(1, event.id, 3, False)
        assert not await repo.respond(1, event.id, 4, "vou", service.clock.now())
    finally:
        await db.close()
