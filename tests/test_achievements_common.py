from datetime import UTC, datetime, timedelta

import pytest

from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    GameProgress,
    LinkedPlayer,
    PlayerAccount,
    PlayerProfile,
    Rarity,
    UnlockedAchievement,
    classify_rarity,
    crossed_milestones,
    group_sessions,
)
from pequeno_principe.domain.play_together import NowPlaying, normalize_title
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.play_together import SQLiteInviteCooldowns
from pequeno_principe.services.play_together import PlayTogetherService
from tests.achievement_provider_contract import (
    assert_achievement_provider_contract,
    assert_presence_provider_contract,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class FakeProvider:
    async def resolve(self, name):
        return PlayerAccount("example", "1", name)

    async def profile(self, player_id):
        return PlayerProfile(player_id, "Player", 10)

    async def recent_games(self, player_id):
        return [GameProgress("2", "Game", 1, 2, 10, 20, NOW)]

    async def achievements(self, player_id, title_id):
        return [UnlockedAchievement("3", title_id, "Game", "Win", 10, 2.0, NOW)]

    async def presences(self, player_ids):
        return dict.fromkeys(player_ids, "Game")


async def test_provider_contracts():
    provider = FakeProvider()
    await assert_achievement_provider_contract(provider, name="Player", player_id="1", title_id="2")
    await assert_presence_provider_contract(provider, ["1", "2"])


def test_rarity_milestones_and_completion():
    assert [classify_rarity(x) for x in (None, 0.99, 1, 4.99, 5, 20, 20.01)] == [
        Rarity.COMMON,
        Rarity.LEGENDARY,
        Rarity.RARE,
        Rarity.RARE,
        Rarity.UNCOMMON,
        Rarity.UNCOMMON,
        Rarity.COMMON,
    ]
    assert crossed_milestones(None, 100_000) == ()
    assert crossed_milestones(9_999, 50_000) == (10_000, 25_000, 50_000)
    assert not GameProgress("1", "Game", 0, 0, None, None, None).completed
    assert GameProgress("1", "Game", 0, None, 100, 100, None).completed


def test_sessions():
    a = LinkedPlayer(1, 1, "a", "p", "P", NOW)
    b = LinkedPlayer(1, 2, "a", "q", "Q", NOW)

    def event(player, key, hours, kind=AchievementKind.ACHIEVEMENT):
        return AchievementEvent(kind, player, key, NOW + timedelta(hours=hours), "g", "Game")

    events = [
        event(a, "3", 7),
        event(b, "4", 1),
        event(a, "2", 3),
        event(a, "1", 0),
        event(a, "5", 1, AchievementKind.MILESTONE),
    ]
    sessions = group_sessions(events)
    assert [[e.key for e in s.events] for s in sessions] == [["1", "2"], ["4"], ["3"]]


def test_normalize():
    assert normalize_title("Halo Infinite™") == normalize_title("halo  infinite")
    assert normalize_title("... ®") == ""


class Clock:
    def __init__(self):
        self.value = NOW

    def now(self):
        return self.value


@pytest.mark.asyncio
async def test_service_and_persistent_cooldowns(tmp_path):
    db = Database(tmp_path / "test.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        clock = Clock()
        service = PlayTogetherService(SQLiteInviteCooldowns(db), clock)
        first = NowPlaying(1, 1, "a", "Halo™")
        same = NowPlaying(1, 1, "b", "halo")
        second = NowPlaying(1, 2, "b", "HALO")
        assert await service.update("a", 1, [first]) == []
        assert await service.update("b", 1, [same]) == []
        invites = await service.update("b", 1, [same, second])
        assert len(invites) == 1 and invites[0].user_ids == (1, 2)
        assert invites[0].platforms == ("a", "b")
        assert await service.update("b", 1, [second]) == []
        assert not await SQLiteInviteCooldowns(db).try_claim(1, "halo", NOW, timedelta(hours=4))
        clock.value += timedelta(minutes=21)
        assert await service.update("b", 1, [second]) == []
        clock.value += timedelta(hours=4)
        assert await service.update("a", 1, [first]) == []
        assert len(await service.update("b", 1, [second])) == 1
    finally:
        await db.close()
