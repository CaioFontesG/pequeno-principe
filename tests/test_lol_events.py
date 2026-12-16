import json
from dataclasses import replace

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
    before, after = Rank(Tier.GOLD, "IV", 10, 4, 3), Rank(Tier.GOLD, "IV", 30, 5, 3)
    snapshots = tuple(
        SnapshotDiff(link, {queue: before}, {queue: after}, (match,), {queue: 1}) for link in (a, b)
    )
    batch = SnapshotEventEngine("lol", [queue], LolMatchSummarizer()).diff(snapshots)
    assert len(batch.matches) == 1
    event = batch.matches[0]
    assert event.group_mvp.link == b
    assert event.results[0].points_change == 20
    assert event.results[0].cs_per_minute == 6


def test_points_change_is_unknown_for_multiple_matches():
    queue = Queue.RANKED_FLEX_SR
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    rank = Rank(Tier.GOLD, "IV", 10)
    match = Match("BR1_1", (participant("a", 1, 1, 1, 100),), queue)
    other = replace(match, id="BR1_2")
    snapshot = SnapshotDiff(link, {queue: rank}, {queue: rank}, (match, other), {queue: 2}, True)
    batch = SnapshotEventEngine("lol", [queue], LolMatchSummarizer()).diff((snapshot,))
    assert all(event.results[0].points_change is None for event in batch.matches)


@pytest.mark.parametrize(
    ("win", "points", "ordered", "expected"),
    [
        (True, 30, False, 20),
        (False, 5, False, -5),
        (True, 10, True, 0),
        (False, 10, True, 0),
        (True, 10, False, None),
        (False, 10, False, None),
        (True, 5, True, None),
        (False, 30, True, None),
    ],
)
def test_lol_points_require_consistent_result(win, points, ordered, expected):
    queue = Queue.RANKED_SOLO_5x5
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    player = replace(participant("a", 1, 1, 1, 100), win=win)
    match = Match("m", (player,), queue)
    before = Rank(Tier.GOLD, "IV", 10, 4, 3)
    after = Rank(Tier.GOLD, "IV", points, 4 + win, 3 + (not win))
    snapshot = SnapshotDiff(link, {queue: before}, {queue: after}, (match,), {queue: 1}, ordered)
    result = SnapshotEventEngine("lol", [queue], LolMatchSummarizer()).diff((snapshot,))
    assert result.matches[0].results[0].points_change == expected


@pytest.mark.parametrize("wins,losses", [(4, 3), (6, 3), (4, 4), (None, None)])
def test_lol_points_require_exact_matching_counter_increment(wins, losses):
    queue = Queue.RANKED_SOLO_5x5
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    match = Match("m", (participant("a", 1, 1, 1, 100),), queue)
    before = Rank(Tier.GOLD, "IV", 10, 4, 3)
    after = Rank(Tier.GOLD, "IV", 10, wins, losses)
    diff = SnapshotDiff(link, {queue: before}, {queue: after}, (match,), {queue: 1}, True)
    assert (
        SnapshotEventEngine("lol", [queue], LolMatchSummarizer())
        .diff((diff,))
        .matches[0]
        .results[0]
        .points_change
        is None
    )


async def test_rank_metadata_roundtrip_and_old_snapshot(tmp_path):
    db = Database(tmp_path / "ranks.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteGameStats(db)
        link = GameLink(1, 1, "lol", "A", "BR", "a")
        queue = Queue.RANKED_SOLO_5x5
        await repo.save_link(link)
        rank = Rank(Tier.GOLD, "IV", None, 7, 3)
        await repo.save_rank(link, queue, rank)
        assert await repo.get_rank(link, queue) == rank
        async with db.transaction() as conn:
            await conn.execute("DELETE FROM game_rank_metadata")
        assert await repo.get_rank(link, queue) == Rank(Tier.GOLD, "IV", 0)
    finally:
        await db.close()


def test_lol_promotion_and_missing_history_do_not_attribute_points():
    queue = Queue.RANKED_SOLO_5x5
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    match = Match("m", (participant("a", 1, 1, 1, 100),), queue)
    before, after = Rank(Tier.GOLD, "IV", 90), Rank(Tier.GOLD, "III", 10)
    engine = SnapshotEventEngine("lol", [queue], LolMatchSummarizer())
    promotion = engine.diff(
        (SnapshotDiff(link, {queue: before}, {queue: after}, (match,), {queue: 1}, True),)
    )
    assert promotion.promotions
    assert promotion.matches[0].results[0].points_change is None
    missing = engine.diff(
        (SnapshotDiff(link, {queue: before}, {queue: after}, (), {queue: 1}, True),)
    )
    assert not missing.matches


async def test_poller_reads_history_before_rank_for_zero_points(tmp_path):
    queue = Queue.RANKED_SOLO_5x5
    link = GameLink(1, 1, "lol", "A", "BR", "a")
    rank = Rank(Tier.GOLD, "IV", 10)
    db = Database(tmp_path / "lol-points.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteGameStats(db)
        await repo.save_link(link)

        class Source:
            ids = []
            calls = []

            async def match_ids(self, *args):
                self.calls.append("history")
                return self.ids

            async def ranks(self, *args):
                self.calls.append("rank")
                return {queue: rank}

            async def match(self, match_id, platform):
                match_queue = None if match_id.startswith("other") else queue
                return Match(match_id, (participant("a", 1, 1, 1, 100),), match_queue)

        class Publisher:
            batches = []

            async def publish(self, guild, game, batch):
                self.batches.append(batch)

        source, publisher = Source(), Publisher()
        engine = SnapshotEventEngine("lol", [queue], LolMatchSummarizer())
        poller = GamePoller("lol", [queue], source, source, repo, engine, publisher)
        await poller.cycle()
        source.ids = ["m"]
        source.calls.clear()
        await poller.cycle()
        assert source.calls == ["history", "rank"]
        assert publisher.batches[-1].matches[0].results[0].points_change is None
        source.ids = ["new", *(f"other{i}" for i in range(19))]
        await poller.cycle()
        assert publisher.batches[-1].matches[0].results[0].points_change is None
    finally:
        await db.close()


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
