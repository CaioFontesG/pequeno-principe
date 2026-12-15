import json

import pytest

from pequeno_principe.domain.game_events import SnapshotDiff
from pequeno_principe.domain.game_stats import (
    Achievement,
    GameLink,
    LolParticipant,
    Mastery,
    Match,
    Queue,
    Rank,
    Tier,
)
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.services.game_events import (
    LolMatchSummarizer,
    SnapshotEventEngine,
)
from pequeno_principe.services.game_poller import GamePoller
from pequeno_principe.services.lol_collectors import ChallengeCollector, MasteryCollector


def participant(puuid, kills, deaths, assists, damage):
    return LolParticipant(
        puuid, "Ahri", True, kills, deaths, assists, 120, damage, 20, 1200, 0, 0, 100
    )


def test_shared_match_mvp_and_points_change():
    queue = Queue.RANKED_SOLO_5x5
    a = GameLink(1, 1, "lol", "A", "BR", "a")
    b = GameLink(1, 2, "lol", "B", "BR", "b")
    match = Match("BR1_1", (participant("a", 4, 2, 6, 100), participant("b", 5, 2, 5, 200)), queue)
    before, after = Rank(Tier.GOLD, "IV", 10), Rank(Tier.GOLD, "IV", 30)
    snapshots = tuple(
        SnapshotDiff(link, {queue: before}, {queue: after}, (match,), {queue: 1}) for link in (a, b)
    )
    batch = SnapshotEventEngine("lol", [queue], LolMatchSummarizer()).diff(snapshots)
    assert len(batch.matches) == 1
    event = batch.matches[0]
    assert event.group_mvp.link == b
    # A penalty between snapshots is indistinguishable from match points.
    assert event.results[0].points_change is None
    assert event.results[0].cs_per_minute == 6


def test_points_change_is_unknown_for_multiple_matches():
    queue = Queue.RANKED_FLEX_SR
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    rank = Rank(Tier.GOLD, "IV", 10)
    match = Match("BR1_1", (participant("a", 1, 1, 1, 100),), queue)
    snapshot = SnapshotDiff(link, {queue: rank}, {queue: rank}, (match,), {queue: 2})
    batch = SnapshotEventEngine("lol", [queue], LolMatchSummarizer()).diff((snapshot,))
    assert batch.matches[0].results[0].points_change is None


@pytest.mark.parametrize("points", [10, 25, 30])
def test_lol_points_cannot_exclude_penalties_between_snapshots(points):
    queue = Queue.RANKED_SOLO_5x5
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    match = Match("m", (participant("a", 1, 1, 1, 100),), queue)
    before, after = Rank(Tier.GOLD, "IV", 10), Rank(Tier.GOLD, "IV", points)
    snapshot = SnapshotDiff(link, {queue: before}, {queue: after}, (match,), {queue: 1})
    result = SnapshotEventEngine("lol", [queue], LolMatchSummarizer()).diff((snapshot,))
    assert result.matches[0].results[0].points_change is None


async def test_collector_baselines_and_changes():
    class Provider:
        challenges = (Achievement(1, "A", "GOLD", None),)
        mastery = (Mastery(1, 9, 100),)

        async def achievements(self, *args):
            return self.challenges

        async def masteries(self, *args):
            return self.mastery

    provider = Provider()
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    challenges, mastery = ChallengeCollector(provider), MasteryCollector(provider)
    result = await challenges.collect(link, None)
    changes, challenge_baseline = result.achievements, result.snapshot
    assert not changes
    result = await mastery.collect(link, None)
    changes, mastery_baseline = result.masteries, result.snapshot
    assert not changes
    provider.challenges = (Achievement(1, "A", "PLATINUM", None),)
    provider.mastery = (Mastery(1, 10, 200),)
    assert len((await challenges.collect(link, challenge_baseline)).achievements) == 1
    assert len((await mastery.collect(link, mastery_baseline)).masteries) == 1


async def test_challenges_group_levels_and_new_titles():
    class Provider:
        items = ()

        async def achievements(self, *args):
            return self.items

    provider = Provider()
    collector = ChallengeCollector(provider)
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    provider.items = (Achievement(1, "A", "SILVER", "Antigo"), Achievement(2, "B", "GOLD", None))
    baseline = (await collector.collect(link, None)).snapshot
    provider.items = (
        Achievement(1, "A", "GOLD", "Novo"),
        Achievement(2, "B", "PLATINUM", None),
        Achievement(3, "C", "SILVER", None),
        Achievement(4, "D", "GOLD", "Título novo"),
        Achievement(5, "E", "DIAMOND", None),
    )
    result = await collector.collect(link, baseline)
    changes, snapshot = result.achievements, result.snapshot
    assert [item.id for item in changes] == [1, 2, 4, 5]
    assert (await collector.collect(link, snapshot)).achievements == ()


async def test_mastery_milestones():
    class Provider:
        items = ()

        async def masteries(self, *args):
            return self.items

    provider = Provider()
    collector = MasteryCollector(provider)
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    provider.items = tuple(Mastery(i, level, 0) for i, level in enumerate((9, 10, 14, 15, 19)))
    baseline = (await collector.collect(link, None)).snapshot
    provider.items = tuple(Mastery(i, level, 0) for i, level in enumerate((10, 11, 15, 19, 20)))
    changes = (await collector.collect(link, baseline)).masteries
    assert [item.champion for item in changes] == [0, 2, 4]


async def test_mastery_snapshot_includes_champions_outside_top():
    class Provider:
        items = ()

        async def masteries(self, *args):
            return self.items

    provider = Provider()
    collector = MasteryCollector(provider)
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    provider.items = tuple(Mastery(i, 12, 1000 - i) for i in range(10)) + (
        Mastery(10, 9, 10),
        Mastery(11, 10, 5),
    )
    result = await collector.collect(link, None)
    changes, baseline = result.masteries, result.snapshot
    assert changes == ()
    provider.items = provider.items[:10] + (Mastery(10, 10, 11), Mastery(11, 10, 1001))
    result = await collector.collect(link, baseline)
    changes, snapshot = result.masteries, result.snapshot
    assert [item.champion for item in changes] == [10]
    assert len(json.loads(snapshot)) == 12


async def test_poll_collector_failure_relink_and_migration_idempotence(tmp_path):
    db = Database(tmp_path / "events.db")
    await db.open()
    try:
        await db.migrate()
        sql = (
            __import__("pathlib").Path(__file__).parents[1]
            / "pequeno_principe/infra/migrations/023_lol_events.sql"
        ).read_text(encoding="utf-8")
        async with db.connection() as connection:
            await connection.executescript(sql)
            await connection.executescript(sql)
        repo = SQLiteGameStats(db)
        link = GameLink(1, 1, "lol", "A", "BR", "a")
        await repo.save_link(link)

        class Provider:
            level = 9

            async def achievements(self, *args):
                raise ValueError("indisponível")

            async def masteries(self, *args):
                return (Mastery(1, self.level, 100),)

            async def ranks(self, *args):
                return {}

            async def match_ids(self, *args):
                return []

        class Publisher:
            batches = []

            async def publish(self, guild, game, batch):
                self.batches.append(batch)

        provider, publisher = Provider(), Publisher()
        poller = GamePoller(
            "lol",
            [],
            provider,
            provider,
            repo,
            SnapshotEventEngine("lol", [], LolMatchSummarizer()),
            publisher,
            collectors=(ChallengeCollector(provider), MasteryCollector(provider)),
        )
        await poller.cycle()
        assert not publisher.batches
        assert await repo.is_baselined(link)
        assert await repo.get_collector_snapshot(link, "masteries") is not None
        provider.level = 10
        await poller.cycle()
        assert publisher.batches[-1].masteries[0][1][0].level == 10
        await repo.save_link(link)
        assert await repo.is_baselined(link)
        assert await repo.get_collector_snapshot(link, "masteries") is not None
        await poller.cycle()
        assert len(publisher.batches) == 2
        assert not publisher.batches[-1].masteries
    finally:
        await db.close()


async def test_relink_during_collection_discards_collector_events(tmp_path):
    db = Database(tmp_path / "relink.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteGameStats(db)
        old = GameLink(1, 1, "lol", "A", "BR", "a")
        new = GameLink(1, 1, "lol", "B", "BR", "b")
        await repo.save_link(old)

        class Provider:
            level = "GOLD"
            relink = False

            async def achievements(self, *args):
                if self.relink:
                    await repo.save_link(new)
                return (Achievement(1, "A", self.level, None),)

            async def ranks(self, *args):
                return {}

            async def match_ids(self, *args):
                return []

        class Publisher:
            batches = []

            async def publish(self, guild, game, batch):
                self.batches.append(batch)

        provider, publisher = Provider(), Publisher()
        poller = GamePoller(
            "lol",
            [],
            provider,
            provider,
            repo,
            SnapshotEventEngine("lol", [], LolMatchSummarizer()),
            publisher,
            collectors=(ChallengeCollector(provider),),
        )
        await poller.cycle()
        provider.level, provider.relink = "PLATINUM", True
        await poller.cycle()
        assert publisher.batches == []
        assert await repo.get_collector_snapshot(new, "challenges") is None
    finally:
        await db.close()
