from datetime import UTC, datetime, timedelta

import pytest

from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.infra.achievements import SQLiteAchievements
from pequeno_principe.infra.database import Database
from pequeno_principe.services.game_pass_digest import GamePassDigest


@pytest.mark.parametrize("failed_method", ["catalog", "names"])
async def test_catalog_failure_retries_discovery_and_delivers_pending(tmp_path, failed_method):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo = SQLiteAchievements(db)
        clock, catalog, publisher = Clock(), Catalog(), Publisher()
        digest = GamePassDigest("xbox", catalog, repo, clock)
        await digest.run(publisher)
        previous = await repo.last_announce("xbox")
        clock.value += timedelta(days=1)
        catalog.ids.append("b")
        await repo.queue_game_pass("xbox", [GamePassGame("pending", "pending")], [1], clock.value)
        original = getattr(catalog, failed_method)

        async def fail(*args):
            raise RuntimeError("catalog unavailable")

        setattr(catalog, failed_method, fail)
        with pytest.raises(RuntimeError, match="catalog unavailable"):
            await digest.run(publisher)
        assert await repo.last_announce("xbox") == previous
        assert publisher.sent == [(1, ["pending"])]

        setattr(catalog, failed_method, original)
        assert [game.product_id for game in await digest.run(publisher)] == ["b"]
        assert await repo.last_announce("xbox") == clock.value
        assert publisher.sent == [(1, ["pending"]), (1, ["b"]), (2, ["b"])]
    finally:
        await db.close()


async def test_partial_delivery_retries_only_failed_guild_without_catalog(tmp_path):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo = SQLiteAchievements(db)
        clock = Clock()
        catalog = Catalog()
        publisher = Publisher()
        digest = GamePassDigest("xbox", catalog, repo, clock)
        await digest.run(publisher)
        clock.value += timedelta(days=1)
        catalog.ids.append("b")
        publisher.fail = {2}
        await digest.run(publisher)
        assert publisher.sent == [(1, ["b"])]
        publisher.fail.clear()
        await digest.run(publisher)
        assert publisher.sent == [(1, ["b"]), (2, ["b"])]
        assert catalog.calls == 2 and catalog.name_calls == 1
    finally:
        await db.close()


async def test_no_channels_retains_new_game_until_first_channel(tmp_path):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        clock, catalog, publisher = Clock(), Catalog(), Publisher()
        digest = GamePassDigest("xbox", catalog, SQLiteAchievements(db), clock)
        await digest.run(publisher)
        clock.value += timedelta(days=1)
        catalog.ids.append("b")
        publisher.guilds = []
        await digest.run(publisher)
        publisher.guilds = [1]
        await digest.run(publisher)
        publisher.guilds.append(2)
        await digest.run(publisher)
        assert publisher.sent == [(1, ["b"])]
        assert catalog.calls == 2 and catalog.name_calls == 1
    finally:
        await db.close()


async def test_pending_queue_is_bounded_expires_and_migration_is_idempotent(tmp_path):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    await db.migrate()
    try:
        repo = SQLiteAchievements(db)
        now = datetime(2026, 1, 1, tzinfo=UTC)
        games = [GamePassGame(str(i), str(i)) for i in range(1001)]
        await repo.queue_game_pass("xbox", games, [1], now)
        pending = await repo.pending_game_pass("xbox", [1], now - timedelta(days=7))
        assert len(pending[1]) == 1000
        assert all(game.product_id != "0" for game in pending[1])
        assert await repo.pending_game_pass("xbox", [1], now) == {}
    finally:
        await db.close()


class Clock:
    value = datetime(2026, 1, 1, tzinfo=UTC)

    def now(self):
        return self.value


class Catalog:
    def __init__(self):
        self.ids = ["a"]
        self.calls = self.name_calls = 0

    async def catalog(self):
        self.calls += 1
        return self.ids

    async def names(self, ids):
        self.name_calls += 1
        return [GamePassGame(i, i) for i in ids]


class Publisher:
    def __init__(self):
        self.guilds = [1, 2]
        self.fail = set()
        self.sent = []

    async def game_pass_guilds(self):
        return self.guilds[:]

    async def publish_game_pass(self, guild_id, games, delivered):
        if guild_id in self.fail:
            return False
        self.sent.append((guild_id, [game.product_id for game in games]))
        await delivered(games)
        return True
