from dataclasses import replace
from datetime import timedelta

import pytest
from test_xbox_core_new import Clock, Provider
from test_xbox_services_new import Cooldowns, DigestPublisher, Publisher, Repo, event, player

from pequeno_principe.domain.achievements import GameProgress, UnlockedAchievement
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.infra.achievements import SQLiteAchievements
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.ports.game_stats import GameRateLimited, GameUnauthorized, GameUnavailable
from pequeno_principe.services.achievement_collector import AchievementCollector
from pequeno_principe.services.achievement_cycle import AchievementCycle
from pequeno_principe.services.achievement_links import AchievementLinks
from pequeno_principe.services.achievement_queries import AchievementQueries
from pequeno_principe.services.game_pass_digest import GamePassDigest
from pequeno_principe.services.play_together import PlayTogetherService


@pytest.mark.parametrize("platform", ["xbox", "steam"])
async def test_collector_ignores_link_replaced_during_api_call(tmp_path, platform):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()
        old = replace(player(1, clock), platform=platform)
        new = replace(old, player_id="replacement")
        await repo.save_link(old)

        async def relink(_):
            await repo.save_link(new)
            return [GameProgress("1", "game", 1, 2, None, None, None)]

        provider.recent_games = relink
        collector = AchievementCollector(provider, repo, clock, milestones=())
        await collector.collect(old)
        assert await repo.state(new) == (False, False, None)
        assert await repo.titles(new) == {}
        assert await repo.pending(platform) == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_track_score_without_milestones(tmp_path):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()
        provider.games = []
        provider.score = 12
        collector = AchievementCollector(
            provider, repo, clock, milestones=(), empty_history_is_private=False, track_score=True
        )
        p = (await AchievementLinks(provider, repo, collector, clock).link(1, 1, "name")).player
        assert await repo.state(p) == (True, False, 12)
        provider.score = 15
        await collector.collect(p)
        assert await repo.state(p) == (True, False, 15)
        provider.score = None
        await collector.collect(p)
        assert await repo.state(p) == (True, False, 15)
        assert await repo.pending("xbox") == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_default_does_not_fetch_profile_without_title_growth(tmp_path):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()
        collector = AchievementCollector(provider, repo, clock)
        p = (await AchievementLinks(provider, repo, collector, clock).link(1, 1, "name")).player

        async def no_profile(*args):
            raise AssertionError("profile should not be called again")

        provider.profile = no_profile
        await collector.collect(p)
        assert await repo.state(p) == (True, False, provider.score)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_steam_baseline_new_title_and_unchanged_writes(tmp_path):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()
        provider.games = []

        async def no_profile(*args):
            raise AssertionError("profile should not be called")

        provider.profile = no_profile
        collector = AchievementCollector(
            provider, repo, clock, milestones=(), empty_history_is_private=False
        )
        result = await AchievementLinks(provider, repo, collector, clock).link(1, 2, "name")
        assert not result.privacy_blocked and not result.baseline_pending
        clock.now_value += timedelta(hours=1)
        provider.games = [GameProgress("1", "game", 1, 2, None, None, None)]
        provider.unlocks = [
            UnlockedAchievement("a", "1", "game", "old", None, None, result.player.linked_at),
            UnlockedAchievement("b", "1", "game", "new", None, None, clock.now()),
            UnlockedAchievement("c", "1", "game", "unknown", None, None, None),
        ]
        await collector.collect(result.player)
        assert [e.key for e in await repo.pending("xbox")] == ["ach:1:b"]

        async def no_write(*args):
            raise AssertionError("unchanged title written")

        repo.save_title = no_write
        await collector.collect(result.player)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_link_failure_and_lookup_unlink(tmp_path):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()

        async def unavailable(*args):
            raise GameUnavailable("secret")

        provider.recent_games = unavailable
        links = AchievementLinks(provider, repo, AchievementCollector(provider, repo, clock), clock)
        result = await links.link(1, 2, "name")
        assert result.baseline_pending and not result.privacy_blocked
        assert await links.get_link(1, 2, "xbox") == result.player
        assert await links.unlink(1, 2, "xbox")
        assert not await links.unlink(1, 2, "xbox")
        assert await links.get_link(1, 2, "xbox") is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_presence_limit_and_safe_logging(caplog):
    clock = Clock()
    p = player(1, clock)
    repo = Repo([p])
    repo.events = [event(p, "secret", clock.now() - timedelta(hours=4))]

    class Source:
        error = GameRateLimited

        async def presences(self, ids):
            raise self.error("presence: HTTP 429")

    class Collector:
        calls = 0

        async def collect(self, p, cache):
            self.calls += 1
            raise ValueError("sensitive")

    source, collector, publisher = Source(), Collector(), Publisher()
    publisher.failure.add("secret")
    cycle = AchievementCycle(
        "xbox", source, repo, collector, PlayTogetherService(Cooldowns(), clock), publisher, clock
    )
    await cycle.run()
    assert collector.calls == 1
    assert "GameRateLimited" in caplog.text and "ValueError" in caplog.text
    assert (
        "RuntimeError" in caplog.text
        and "sensitive" not in caplog.text
        and "secret" not in caplog.text
    )
    caplog.clear()
    source.error = GameUnauthorized
    await cycle.run()
    assert collector.calls == 1
    assert (
        sum(r.levelname == "ERROR" and "GameUnauthorized" in r.message for r in caplog.records) == 1
    )


@pytest.mark.asyncio
async def test_recent_games_has_independent_cache():
    class Source:
        calls = 0

        async def recent_games(self, player_id):
            self.calls += 1
            return []

    source = Source()
    caches = [TtlCache(60, 2) for _ in range(3)]
    queries = AchievementQueries("steam", source, Repo(), *caches)
    assert await queries.recent_games("1") == await queries.recent_games("1") == []
    assert source.calls == 1


@pytest.mark.asyncio
async def test_digest_empty_first_read_then_catalog_is_baseline():
    clock, repo = Clock(), Repo()

    class Catalog:
        ids = []

        async def catalog(self):
            return self.ids

        async def names(self, ids):
            return [GamePassGame(i, i) for i in ids]

    async def publish(games):
        raise AssertionError("baseline should not be published")

    catalog = Catalog()
    digest = GamePassDigest("xbox", catalog, repo, clock)
    publish = DigestPublisher(publish)
    assert await digest.run(publish) == []
    assert repo.last == clock.now() and not repo.seen

    clock.now_value += timedelta(days=1)
    catalog.ids = ["a", "b"]
    assert await digest.run(publish) == []
    assert repo.last == clock.now() and repo.seen == {"a", "b"}


@pytest.mark.asyncio
async def test_digest_empty_and_failed_publication():
    clock, repo = Clock(), Repo()

    class Catalog:
        ids = ["a"]

        async def catalog(self):
            return self.ids

        async def names(self, ids):
            return [GamePassGame(i, i) for i in ids]

    catalog = Catalog()
    digest = GamePassDigest("xbox", catalog, repo, clock)

    async def fail(games):
        raise RuntimeError()

    fail = DigestPublisher(fail)
    await digest.run(fail)
    clock.now_value += timedelta(days=1)
    catalog.ids.append("b")
    await digest.run(fail)
    assert repo.seen == {"a", "b"} and repo.last == clock.now()
    published = []

    async def publish(games):
        published.extend(games)

    await digest.run(DigestPublisher(publish))
    assert published == [GamePassGame("b", "b")] and repo.seen == {"a", "b"}


@pytest.mark.asyncio
@pytest.mark.parametrize("ids", [[], ["a"], ["a", "b"]])
async def test_digest_empty_daily_check_is_recorded(ids):
    clock, repo = Clock(), Repo()
    repo.last = clock.now() - timedelta(days=1)
    repo.seen = {"a"}

    class Catalog:
        calls = 0

        async def catalog(self):
            self.calls += 1
            return ids

        async def names(self, unseen):
            return []

    async def publish(games):
        raise AssertionError("nothing should be published")

    catalog = Catalog()
    digest = GamePassDigest("xbox", catalog, repo, clock)
    publish = DigestPublisher(publish)
    assert await digest.run(publish) == []
    assert repo.last == clock.now() and repo.seen == {"a"}
    assert await digest.run(publish) == []
    assert catalog.calls == 1
