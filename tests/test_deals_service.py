import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from pequeno_principe.domain.deals import Deal
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.deals_repository import SQLiteDeals
from pequeno_principe.infra.game_following import SQLiteGameFollowing
from pequeno_principe.services.deals import DealsService
from pequeno_principe.services.game_following import GameFollowingService
from pequeno_principe.services.scheduler import Scheduler


class Clock:
    def __init__(self):
        self.value = datetime(2026, 1, 1, tzinfo=UTC)

    def now(self):
        return self.value


def deal(platform, ident, name=None, price=50):
    return Deal(
        platform, str(ident), name or f"Game {ident}", 100, price, 50, "https://example.com"
    )


class Provider:
    def __init__(self, platform, deals):
        self.platform, self.items = platform, deals
        self.calls = self.finds = 0
        self.fail = False

    async def deals(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError()
        return self.items

    async def find(self, name):
        self.finds += 1
        return None

    async def prices(self, products):
        return []


class Publisher:
    def __init__(self, guilds=(1,)):
        self.guilds, self.posts, self.alerts = guilds, [], []
        self.success = True

    async def deal_guilds(self):
        return self.guilds

    async def publish_deals(self, guild, sections):
        self.posts.append((guild, sections))
        return self.success

    async def alert_user(self, user, items):
        self.alerts.append((user, items))
        return self.success


@pytest.fixture
async def setup(tmp_path):
    db = Database(tmp_path / "deals.sqlite")
    await db.open()
    await db.migrate()
    clock = Clock()
    following = GameFollowingService(SQLiteGameFollowing(db), clock)
    yield db, clock, following
    await db.close()


@pytest.mark.asyncio
async def test_digest_renewal_and_failure(setup):
    db, clock, following = setup
    xbox = Provider("xbox", [deal("xbox", i) for i in range(10)])
    steam = Provider("steam", [deal("steam", i) for i in range(10)])
    service = DealsService([xbox, steam], SQLiteDeals(db), following, clock)
    publisher = Publisher()
    await service.run(publisher)
    assert [len(next(iter(post[1].values()))) for post in publisher.posts] == [10, 10]
    clock.value += timedelta(days=8)
    await service.run(publisher)
    assert len(publisher.posts) == 2
    xbox.items = [deal("xbox", i) for i in range(4, 14)]
    await service.run(publisher)
    assert len(publisher.posts) == 2
    xbox.items = [deal("xbox", i) for i in range(5, 15)]
    steam.fail = True
    publisher.success = False
    await service.run(publisher)
    assert len(publisher.posts[-1][1]["xbox"]) == 10
    publisher.success = True
    clock.value += timedelta(days=1)
    await service.run(publisher)
    assert len(publisher.posts) == 4
    steam.fail = False
    await service.run(publisher)
    assert len(publisher.posts) == 4
    assert await service.next_due() > clock.now()


@pytest.mark.asyncio
async def test_alerts_cache_optout_and_guild_isolation(setup):
    db, clock, following = setup
    for guild in (1, 2):
        await following.follow(guild, 7, "Elden Ring")
    await following.follow(1, 8, "Elden Ring")
    provider = Provider(
        "steam",
        [deal("steam", "ring", "Elden Ring"), deal("steam", "night", "Elden Ring Nightreign")],
    )
    service = DealsService([provider], SQLiteDeals(db), following, clock)
    await service.set_alerts(1, 8, False)
    publisher = Publisher((1, 2))
    await service.run(publisher)
    assert len(publisher.alerts) == 1
    assert {g for g, _ in publisher.alerts[0][1]} == {1, 2}
    assert all(d.product_id == "ring" for _, d in publisher.alerts[0][1])
    await service.run(publisher)
    assert len(publisher.alerts) == 1
    assert provider.finds == 1
    provider.items = [deal("steam", "ring", "Elden Ring", 30)]
    await service.run(publisher)
    assert len(publisher.alerts) == 2
    await service.set_alerts(1, 7, False)
    provider.items = [deal("steam", "ring", "Elden Ring", 20)]
    await service.run(publisher)
    assert [g for g, _ in publisher.alerts[-1][1]] == [2]


@pytest.mark.asyncio
async def test_empty_guilds_and_scheduler_do_not_spin(setup):
    db, clock, following = setup
    provider = Provider("steam", [])
    service = DealsService([provider], SQLiteDeals(db), following, clock)
    publisher = Publisher(())

    async def run_due():
        await service.run(publisher)

    scheduler = Scheduler(clock, service.next_due, run_due)
    task = asyncio.create_task(scheduler.run())
    await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert provider.calls == 0
    assert await service.repository.checked_at() is None
    assert await service.next_due() > clock.now()


@pytest.mark.asyncio
async def test_failed_alert_is_retried(setup):
    db, clock, following = setup
    await following.follow(1, 7, "Elden Ring")
    provider = Provider("steam", [deal("steam", "ring", "Elden Ring")])
    service = DealsService([provider], SQLiteDeals(db), following, clock)
    publisher = Publisher()
    publisher.success = False
    await service.run(publisher)
    clock.value += timedelta(days=1)
    publisher.success = True
    await service.run(publisher)
    await service.run(publisher)
    assert len(publisher.alerts) == 2
