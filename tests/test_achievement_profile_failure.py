from datetime import timedelta

import pytest
from test_xbox_core_new import Clock, Provider

from pequeno_principe.domain.achievements import GameProgress, UnlockedAchievement
from pequeno_principe.infra.achievements import SQLiteAchievements
from pequeno_principe.infra.database import Database
from pequeno_principe.ports.achievements import PrivacyRestricted
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameUnauthorized,
    GameUnavailable,
)
from pequeno_principe.services.achievement_collector import AchievementCollector
from pequeno_principe.services.achievement_links import AchievementLinks


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [GameRateLimited, GameUnavailable, GameNotFound])
async def test_profile_failure_and_recovery(tmp_path, error, caplog):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()
        original_profile = provider.profile
        calls = 0

        async def fail(*args):
            nonlocal calls
            calls += 1
            raise error("profile unavailable")

        provider.profile = fail
        collector = AchievementCollector(provider, repo, clock)
        links = AchievementLinks(provider, repo, collector, clock)
        result = await links.link(1, 1, "name")
        player = result.player
        assert not result.baseline_pending
        assert await repo.state(player) == (True, False, None)
        assert "profile" in caplog.text

        clock.now_value += timedelta(hours=1)
        provider.games = [GameProgress("1", "Game", 2, 4, 20, 40, clock.now())]
        provider.unlocks = [UnlockedAchievement("new", "1", "Game", "New", 10, None, clock.now())]
        cache = {}
        await collector.collect(player, cache)
        await collector.collect(player, cache)
        assert calls == 2
        assert [event.key for event in await repo.pending("xbox")] == ["ach:1:new"]

        provider.profile = original_profile
        provider.score = 10010
        await collector.collect(player)
        assert await repo.state(player) == (True, False, 10010)
        assert [event.key for event in await repo.pending("xbox")] == ["ach:1:new"]

        provider.score = 25010
        provider.games = [GameProgress("1", "Game", 3, 4, 30, 40, clock.now())]
        await collector.collect(player)
        assert {event.key for event in await repo.pending("xbox")} == {
            "ach:1:new",
            "milestone:25000",
        }

        provider.profile = fail
        provider.games = [GameProgress("1", "Game", 4, 5, 40, 50, clock.now())]
        await collector.collect(player)
        assert (await repo.state(player))[2] == 25010
        provider.profile = original_profile
        provider.score = 50010
        await collector.collect(player)
        assert (await repo.state(player))[2] == 25010
        assert "milestone:50000" not in {event.key for event in await repo.pending("xbox")}
        provider.games = [GameProgress("1", "Game", 5, 6, 50, 60, clock.now())]
        await collector.collect(player)
        assert (await repo.state(player))[2] == 50010
        assert "milestone:50000" in {event.key for event in await repo.pending("xbox")}
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [PrivacyRestricted, GameUnauthorized])
async def test_profile_privacy_and_unauthorized(tmp_path, error):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()
        collector = AchievementCollector(provider, repo, clock)
        links = AchievementLinks(provider, repo, collector, clock)
        player = (await links.link(1, 1, "name")).player
        provider.games = [GameProgress("1", "Game", 2, 4, 20, 40, clock.now())]

        async def fail(*args):
            raise error()

        provider.profile = fail
        if error is PrivacyRestricted:
            assert await collector.collect(player)
            assert (await repo.state(player))[1]
        else:
            with pytest.raises(GameUnauthorized):
                await collector.collect(player)
    finally:
        await db.close()
