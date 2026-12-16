from datetime import UTC, datetime, timedelta

import pytest

from pequeno_principe.domain.achievement_readiness import session_ready
from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    LinkedPlayer,
    group_sessions,
)
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.infra.request_budget import Priority, RequestBudget
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.ports.game_stats import GameRateLimited, GameUnauthorized
from pequeno_principe.ports.messages import Delivery
from pequeno_principe.services.achievement_cycle import AchievementCycle
from pequeno_principe.services.achievement_queries import AchievementQueries
from pequeno_principe.services.game_pass_digest import GamePassDigest
from pequeno_principe.services.play_together import PlayTogetherService
from pequeno_principe.services.polling_schedules import (
    AdaptiveBudgetSchedule,
    FixedIntervalSchedule,
)


class Clock:
    def __init__(self):
        self.time = datetime(2025, 1, 1, tzinfo=UTC)

    def now(self):
        return self.time


class Repo:
    def __init__(self, players=()):
        self.players, self.events, self.delivered = list(players), [], []
        self.seen, self.last = set(), None
        self.game_pass_pending = {}

    async def links(self, platform):
        return self.players

    async def get_link(self, guild_id, user_id, platform):
        return next(
            (
                p
                for p in self.players
                if (p.guild_id, p.user_id, p.platform) == (guild_id, user_id, platform)
            ),
            None,
        )

    async def pending(self, platform):
        return [e for e in self.events if e.key not in self.delivered]

    async def mark_delivered(self, event):
        self.delivered.append(event.key)

    async def seen_ids(self, platform):
        return self.seen

    async def save_seen(self, platform, ids):
        self.seen.update(ids)

    async def last_announce(self, platform):
        return self.last

    async def set_last_announce(self, platform, when):
        self.last = when

    async def queue_game_pass(self, platform, games, guilds, now):
        self.seen.update(game.product_id for game in games)
        for guild in guilds:
            self.game_pass_pending.setdefault(guild, []).extend(games)

    async def pending_game_pass(self, platform, guilds, cutoff):
        return dict(self.game_pass_pending)

    async def delivered_game_pass(self, platform, guild, games):
        self.game_pass_pending.pop(guild, None)


class DigestPublisher:
    def __init__(self, callback):
        self.callback = callback

    async def game_pass_guilds(self):
        return [1]

    async def publish_game_pass(self, guild, games, delivered):
        await self.callback(games)
        await delivered(games)
        return True


class Cooldowns:
    def __init__(self):
        self.last = {}

    async def try_claim(self, guild, title, now, cooldown):
        key = guild, title
        if key in self.last and now - self.last[key] < cooldown:
            return False
        self.last[key] = now
        return True


class Publisher:
    def __init__(self):
        self.failure = set()
        self.calls = []

    async def publish_session(self, session, coins=None, delivered=None):
        self.calls.append(session)
        if session.events[0].key in self.failure:
            raise RuntimeError()
        return Delivery.NOT_CONFIGURED

    async def publish_milestone(self, event):
        self.calls.append(event)
        if event.key in self.failure:
            raise RuntimeError()
        return Delivery.DONE

    async def publish_invite(self, invite):
        self.calls.append(invite)
        return True


def player(i, clock):
    return LinkedPlayer(1, i, "xbox", str(i), str(i), clock.now() - timedelta(days=1))


def event(p, key, at, kind=AchievementKind.ACHIEVEMENT):
    return AchievementEvent(kind, p, key, at, "game", "Game", key)


def test_readiness_and_grouping():
    clock = Clock()
    p = player(1, clock)
    events = [
        event(p, "a", clock.now() - timedelta(minutes=31)),
        event(p, "b", clock.now() - timedelta(minutes=5)),
    ]
    session = group_sessions(events)[0]
    assert not session_ready(session, "GAME", clock.now())
    assert session_ready(session, None, clock.now())
    assert session_ready(session, "Game", clock.now() + timedelta(minutes=26))
    assert session_ready(session, "Game", clock.now() + timedelta(hours=3))


@pytest.mark.asyncio
async def test_cycle_invites_and_delivery():
    clock = Clock()
    players = [player(1, clock), player(2, clock)]
    repo = Repo(players)
    repo.events = [
        event(players[0], "ok", clock.now()),
        event(players[1], "fail", clock.now()),
        event(players[0], "milestone", clock.now(), AchievementKind.MILESTONE),
    ]

    class Provider:
        async def presences(self, ids):
            return dict.fromkeys(ids, "Game")

    class Collector:
        async def collect(self, p, cache):
            pass

    pub = Publisher()
    pub.failure.add("fail")
    cycle = AchievementCycle(
        "xbox", Provider(), repo, Collector(), PlayTogetherService(Cooldowns(), clock), pub, clock
    )
    invites, ready = await cycle.run()
    assert len(invites) == 1 and not ready and repo.delivered == ["milestone"]
    clock.time += timedelta(minutes=31)
    invites, ready = await cycle.run()
    assert (
        not invites and len(ready) == 2 and "ok" in repo.delivered and "fail" not in repo.delivered
    )


@pytest.mark.asyncio
async def test_hour_budget_and_stop():
    clock = Clock()
    budget = RequestBudget(clock=lambda: clock.now().timestamp())
    players = [player(i, clock) for i in range(20)]

    class Provider:
        async def presences(self, ids):
            if not budget.try_acquire(Priority.PRESENCE):
                raise GameRateLimited()
            return dict.fromkeys(ids)

    class Collector:
        calls = 0
        error = None

        async def collect(self, p, cache):
            self.calls += 1
            if self.error:
                raise self.error()
            assert budget.try_acquire(Priority.ACHIEVEMENTS)

    collector = Collector()
    cycle = AchievementCycle(
        "xbox",
        Provider(),
        Repo(players),
        collector,
        PlayTogetherService(Cooldowns(), clock),
        Publisher(),
        clock,
        schedule=FixedIntervalSchedule(3600),
    )
    for _ in range(60):
        await cycle.run()
        clock.time += timedelta(minutes=1)
    assert collector.calls == 20 and len(budget._requests) == 80
    for error in (GameRateLimited, GameUnauthorized):
        collector.error = error
        before = collector.calls
        await cycle.run()
        assert collector.calls == before + 1


@pytest.mark.asyncio
async def test_schedule_keeps_all_links_and_reuses_presence_for_pending():
    clock = Clock()
    first = LinkedPlayer(1, 1, "generic", "same", "name", clock.now())
    second = LinkedPlayer(2, 2, "generic", "same", "name", clock.now())
    repo = Repo([first, second])

    class Provider:
        calls = 0

        async def presences(self, ids):
            self.calls += 1
            return {"same": "Other"}

    class Collector:
        calls = []

        async def collect(self, link, cache):
            self.calls.append(link)

    class Invites:
        calls = 0

        async def update(self, platform, guild, playing):
            self.calls += 1
            return []

    provider, collector, invites, publisher = Provider(), Collector(), Invites(), Publisher()
    cycle = AchievementCycle(
        "generic",
        provider,
        repo,
        collector,
        invites,
        publisher,
        clock,
        schedule=AdaptiveBudgetSchedule(lambda: 22),
    )
    await cycle.run()
    assert collector.calls == [first, second]
    assert invites.calls == 2 and provider.calls == 1
    repo.events = [event(first, "pending", clock.now())]
    clock.time += timedelta(seconds=60)
    await cycle.run()
    assert repo.delivered == ["pending"]
    assert invites.calls == 2 and provider.calls == 1


@pytest.mark.asyncio
async def test_rate_limit_only_marks_attempted_ids():
    clock = Clock()
    players = [player(i, clock) for i in range(3)]
    schedule = FixedIntervalSchedule(600)

    class Collector:
        calls = []

        async def collect(self, link, cache):
            self.calls.append(link)
            if link == players[1]:
                raise GameRateLimited()

    collector = Collector()
    cycle = AchievementCycle(
        "generic", None, Repo(players), collector, None, Publisher(), clock, schedule=schedule
    )
    await cycle.run()
    assert collector.calls == players[:2]
    assert schedule.due(players, clock.now().timestamp()) == players[1:]


@pytest.mark.asyncio
async def test_game_pass_baseline_daily_and_unseen():
    clock, repo = Clock(), Repo()

    class Catalog:
        ids = ["a"]

        async def catalog(self):
            return self.ids

        async def names(self, ids):
            return [GamePassGame(i, i.upper()) for i in ids]

    catalog = Catalog()
    digest = GamePassDigest("xbox", catalog, repo, clock)

    async def publish(games):
        pass

    publish = DigestPublisher(publish)
    assert await digest.run(publish) == []
    catalog.ids = ["a", "b"]
    assert await digest.run(publish) == []
    clock.time += timedelta(days=1)
    assert await digest.run(publish) == [GamePassGame("b", "B")]
    clock.time += timedelta(days=1)
    assert await digest.run(publish) == []


@pytest.mark.asyncio
async def test_queries_cache_and_guild_isolation():
    clock = Clock()
    p = player(1, clock)
    other = LinkedPlayer(2, 2, "xbox", "2", "Other", clock.now())

    class Provider:
        profiles = 0
        batches = 0

        async def profile(self, player_id):
            self.profiles += 1
            return player_id

        async def presences(self, ids):
            self.batches += 1
            return dict.fromkeys(ids, "Game")

    provider = Provider()

    def ticks():
        return clock.now().timestamp()

    queries = AchievementQueries(
        "xbox",
        provider,
        Repo([p, other]),
        TtlCache(600, 128, ticks),
        TtlCache(60, 128, ticks),
        TtlCache(600, 128, ticks),
    )
    assert await queries.profile("1") == await queries.profile("1") == "1"
    assert await queries.online(1) == [(p, "Game")]
    assert await queries.online(1) == [(p, "Game")]
    assert (provider.profiles, provider.batches) == (1, 1)
    clock.time += timedelta(seconds=61)
    await queries.online(1)
    assert provider.batches == 2
