from datetime import UTC, datetime, timedelta, timezone

import pytest

from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    LinkedPlayer,
    Rarity,
)
from pequeno_principe.domain.game_events import EventBatch, LolMatchResult, RankedMatchEvent
from pequeno_principe.domain.game_stats import GameLink, LolParticipant, Queue
from pequeno_principe.domain.weekly_summary import WeeklyAchievement
from pequeno_principe.infra.achievements import SQLiteAchievements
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
    assert start == datetime(2025, 12, 29, 0, tzinfo=UTC)
    assert end == datetime(2026, 1, 5, 0, tzinfo=UTC)
    assert window(end - timedelta(seconds=1))[1] == end - timedelta(days=7)
    assert window(end + timedelta(days=7))[0] == end


def test_empty_sections():
    assert summarize([], []) == []
    lines = summarize([], [WeeklyAchievement(1, "steam", "Jogo", "Rara", None, 0.5)])
    assert len(lines) == 1
    assert "Rara" in lines[0][1]


async def test_recorded_achievement_appears_in_summary(tmp_path):
    db = Database(tmp_path / "achievements.sqlite")
    await db.open()
    await db.migrate()
    now = datetime(2026, 1, 5, 0, tzinfo=UTC)
    player = LinkedPlayer(1, 2, "xbox", "player", "Nome", now)
    achievements = SQLiteAchievements(db)
    await achievements.save_link(player)
    event = AchievementEvent(
        AchievementKind.ACHIEVEMENT,
        player,
        "key",
        datetime(2026, 1, 4, 15, tzinfo=timezone(timedelta(hours=-3))),
        "title",
        "Jogo",
        "Rara",
        10,
        0.5,
    )
    assert await achievements.insert_event(event)

    class Clock:
        def now(self):
            return now

    class Publisher:
        lines = []

        async def publish_summary(self, guild, lines):
            self.lines.append((guild, lines))
            return True

    publisher = Publisher()
    await WeeklySummary(SQLiteWeeklyRepository(db), publisher, Clock()).tick()
    assert len(publisher.lines) == 1
    assert publisher.lines[0][0] == 1
    assert "Rara" in publisher.lines[0][1][0][1]
    await db.close()


async def test_uncommon_and_legacy_events_in_weekly_summary(tmp_path):
    db = Database(tmp_path / "uncommon.sqlite")
    await db.open()
    try:
        await db.migrate()
        now = datetime(2026, 1, 4, tzinfo=UTC)
        player = LinkedPlayer(1, 2, "steam", "player", "Nome", now)
        repo = SQLiteAchievements(db)
        await repo.save_link(player)
        for key, percentage in (("new", 20), ("old", 5)):
            event = AchievementEvent(
                AchievementKind.ACHIEVEMENT,
                player,
                key,
                now,
                title_name="Jogo",
                name=key,
                rarity_percentage=percentage,
            )
            assert await repo.insert_event(event)
        async with db.connection() as conn:
            async with conn.execute(
                "SELECT rarity FROM achievement_events WHERE key='new'"
            ) as cursor:
                assert (await cursor.fetchone())[0] == "uncommon"
            await conn.execute("UPDATE achievement_events SET rarity='common' WHERE key='old'")
        assert [event.rarity for event in await repo.pending("steam")] == [
            Rarity.UNCOMMON,
            Rarity.UNCOMMON,
        ]
        weekly = await SQLiteWeeklyRepository(db).achievements(
            1, now - timedelta(days=1), now + timedelta(days=1)
        )
        assert "old" in summarize([], weekly)[0][1]
    finally:
        await db.close()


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


async def test_sunday_22_match_in_next_summary(tmp_path):
    db = Database(tmp_path / "sunday.sqlite")
    await db.open()
    await db.migrate()
    repo = SQLiteWeeklyRepository(db)
    now = datetime(2026, 1, 5, 1, tzinfo=UTC)  # Sunday 22:00 in São Paulo

    class Clock:
        def now(self):
            return now

    class Publisher:
        lines = []

        async def publish_summary(self, guild, lines):
            self.lines.append(lines)
            return True

    from pequeno_principe.domain.weekly_summary import WeeklyMatch

    await repo.record([WeeklyMatch(1, 2, "lol", "match", 420, True, None, "Ahri", 0, 0, now)])
    publisher = Publisher()
    service = WeeklySummary(repo, publisher, Clock())
    await service.tick()
    assert not publisher.lines
    now = datetime(2026, 1, 12, 0, tzinfo=UTC)
    await service.tick()
    assert len(publisher.lines) == 1
    assert "Ahri" in publisher.lines[0][0][1]
    await db.close()
