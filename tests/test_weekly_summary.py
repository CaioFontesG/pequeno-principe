from datetime import UTC, datetime, timedelta

import pytest

from pequeno_principe.domain.game_events import EventBatch, LolMatchResult, RankedMatchEvent
from pequeno_principe.domain.game_stats import GameLink, LolParticipant, Queue
from pequeno_principe.domain.weekly_summary import WeeklyAchievement
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.weekly_summary import SQLiteWeeklyRepository
from pequeno_principe.services.weekly_summary import (
    RecordingPublisher,
    WeeklySummary,
    summarize,
    window,
)


def test_window_timezone_and_year():
    start, end = window(datetime(2026, 1, 5, 0, 0, tzinfo=UTC))
    assert start == datetime(2025, 12, 29, 3, tzinfo=UTC)
    assert end == datetime(2026, 1, 5, 0, tzinfo=UTC)
    assert window(end - timedelta(seconds=1))[1] == end - timedelta(days=7)


def test_empty_sections():
    assert summarize([], []) == []
    lines = summarize([], [WeeklyAchievement(1, "steam", "Jogo", "Rara", None, 0.5)])
    assert len(lines) == 1
    assert "Rara" in lines[0][1]


@pytest.mark.asyncio
async def test_record_and_send_idempotently(tmp_path):
    db = Database(tmp_path / "test.sqlite")
    await db.open()
    await db.migrate()
    repo = SQLiteWeeklyRepository(db)
    now = datetime(2026, 1, 4, 23, tzinfo=UTC)

    class Clock:
        def now(self):
            return now

    class Delegate:
        calls = 0

        async def publish(self, guild_id, game, batch):
            self.calls += 1

    class Publisher:
        calls = 0

        async def publish_summary(self, guild, lines):
            self.calls += 1
            return True

    link = GameLink(1, 2, "lol", "nome", "tag", "puuid")
    player = LolParticipant("puuid", "Ahri", True, 1, 2, 3, 4, 5, 6, 100, 1, 0, 100)
    match = RankedMatchEvent(
        "lol", 1, Queue.RANKED_SOLO_5x5, "id", (LolMatchResult(link, player, 10),)
    )
    batch = EventBatch((), (match,))
    delegate = Delegate()
    recorder = RecordingPublisher(repo, delegate, Clock())
    await recorder.publish(1, "lol", batch)
    await recorder.publish(1, "lol", batch)
    assert delegate.calls == 2
    assert len(await repo.matches(1, now - timedelta(days=1), now + timedelta(days=1))) == 1
    now += timedelta(hours=2)
    publisher = Publisher()
    service = WeeklySummary(repo, publisher, Clock())
    await service.tick()
    await service.tick()
    assert publisher.calls == 1
    await db.close()
