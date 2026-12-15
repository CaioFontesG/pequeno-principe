import pytest

from pequeno_principe.domain.game_events import (
    SnapshotUpdate,
    match_delivery_key,
    promotion_delivery_key,
)
from pequeno_principe.domain.game_stats import GameLink, Match, Participant, Queue, Rank, Tier, Unit
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.ports.game_stats import GameUnauthorized
from pequeno_principe.services.game_events import SnapshotEventEngine, TftMatchSummarizer
from pequeno_principe.services.game_poller import GamePoller

Q = Queue.RANKED_TFT


class Source:
    def __init__(self):
        self.ids = {}
        self.rank = Rank(Tier.GOLD, "IV", 0)
        self.calls = []
        self.failure = {}

    async def ranks(self, puuid, platform):
        if puuid in self.failure:
            raise self.failure[puuid]
        return {Q: self.rank}

    async def match_ids(self, puuid, platform):
        return self.ids.get(puuid, [])

    async def match(self, match_id, platform):
        self.calls.append(match_id)
        return Match(match_id, (Participant("a", 1, 9), Participant("b", 2, 8)), Q)


class Publisher:
    def __init__(self):
        self.batches = []
        self.fail = False

    async def publish(self, guild_id, game, batch):
        self.batches.append(batch)
        if self.fail:
            raise RuntimeError("delivery failed")


@pytest.fixture
async def setup(tmp_path):
    db = Database(tmp_path / "game.db")
    await db.open()
    await db.migrate()
    repo = SQLiteGameStats(db)
    source = Source()
    publisher = Publisher()
    poller = GamePoller(
        "tft",
        [Q],
        source,
        source,
        repo,
        SnapshotEventEngine("tft", [Q], TftMatchSummarizer()),
        publisher,
    )
    yield repo, source, publisher, poller
    await db.close()


async def test_baseline_empty_first_match_shared_and_promotion(setup):
    repo, source, publisher, poller = setup
    a, b = (GameLink(1, i, "tft", p, "tag", p) for i, p in ((1, "a"), (2, "b")))
    await repo.save_link(a)
    await repo.save_link(b)
    await poller.cycle()
    assert not publisher.batches
    source.ids = {"a": ["m"], "b": ["m"]}
    source.rank = Rank(Tier.GOLD, "III", 0)
    await poller.cycle()
    batch = publisher.batches[-1]
    assert len(batch.promotions) == 2
    assert len(batch.matches) == 1 and len(batch.matches[0].results) == 2
    assert batch.matches[0].results[0].placement == 1
    assert source.calls == ["m"]
    await poller.cycle()
    assert not publisher.batches[-1].matches and not publisher.batches[-1].promotions


async def test_tft_streak_persists_and_reprocessing_does_not_increment(setup):
    repo, source, publisher, poller = setup
    link = GameLink(1, 1, "tft", "a", "tag", "a")
    await repo.save_link(link)
    source.ids["a"] = ["baseline"]
    await poller.cycle()
    assert (await repo.get_link(1, 1, "tft")).first_streak == 0
    source.ids["a"] = ["second", "first", "baseline"]
    await poller.cycle()
    assert (await repo.get_link(1, 1, "tft")).first_streak == 2
    assert publisher.batches[-1].matches[0].results[0].first_streak == 2
    await poller.cycle()
    assert (await repo.get_link(1, 1, "tft")).first_streak == 2


async def test_catalog_failure_does_not_stop_cycle(setup, caplog):
    repo, source, publisher, poller = setup
    link = GameLink(1, 1, "tft", "a", "tag", "a")
    await repo.save_link(link)
    await poller.cycle()

    class BrokenCatalog:
        async def cost_for(self, api_name):
            raise RuntimeError("secret-url")

    async def match(match_id, platform):
        return Match(match_id, (Participant("a", 1, 8, units=(Unit("x", 3),)),), Q)

    source.match = match
    poller.engine.summarizer.catalog = BrokenCatalog()
    source.ids["a"] = ["new"]
    await poller.cycle()
    assert await repo.was_match_processed(link, "new")
    assert not publisher.batches[-1].tft_events
    assert "secret-url" not in caplog.text


async def test_limit_retry_delivery_log_and_relink(setup):
    repo, source, publisher, poller = setup
    link = GameLink(1, 1, "tft", "a", "tag", "a")
    await repo.save_link(link)
    await poller.cycle()
    source.ids["a"] = [str(i) for i in range(7)]
    publisher.fail = True
    await poller.cycle()
    assert not await repo.was_match_processed(link, "0")
    publisher.fail = False
    await poller.cycle()
    assert len(publisher.batches[-1].matches) == 7
    assert await repo.was_match_processed(link, "6")
    assert not await repo.was_delivered(1, "tft", "match:0")
    await repo.mark_delivered(1, "tft", "match:0")
    await repo.mark_delivered(1, "tft", "match:0")
    assert await repo.was_delivered(1, "tft", "match:0")
    await repo.save_link(link)
    assert await repo.is_baselined(link)
    assert await repo.was_match_processed(link, "0")
    await repo.delete_link(1, 1, "tft")
    assert await repo.get_rank(link, Q) is None


async def test_failure_isolation_and_unauthorized(setup, caplog):
    repo, source, publisher, poller = setup
    for i, p in enumerate(("a", "b"), 1):
        await repo.save_link(GameLink(1, i, "tft", p, "t", p))
    source.failure["a"] = ValueError("oops")
    await poller.cycle()
    assert await repo.is_baselined(GameLink(1, 2, "tft", "b", "t", "b"))
    source.failure["a"] = GameUnauthorized("secret")
    await poller.cycle()
    assert "chave da API recusada" in caplog.text
    assert "secret" not in caplog.text
    assert not publisher.batches


async def test_partial_delivery_is_deduplicated_after_restart(setup):
    repo, source, _, poller = setup
    link = GameLink(1, 1, "tft", "a", "tag", "a")
    await repo.save_link(link)
    await poller.cycle()
    source.rank = Rank(Tier.GOLD, "III", 0)
    source.ids["a"] = ["m"]
    sent = []

    class PartialPublisher:
        fail = True

        async def publish(self, guild_id, game, batch):
            for event, key in [(p, promotion_delivery_key(p)) for p in batch.promotions] + [
                (m, match_delivery_key(m)) for m in batch.matches
            ]:
                if await repo.was_delivered(guild_id, game, key):
                    continue
                if self.fail and key.startswith("match:"):
                    self.fail = False
                    raise RuntimeError("failed")
                sent.append(event)
                await repo.mark_delivered(guild_id, game, key)

    publisher = PartialPublisher()
    poller.publisher = publisher
    await poller.cycle()
    assert len(sent) == 1
    restarted = GamePoller("tft", [Q], source, source, repo, poller.engine, publisher)
    await restarted.cycle()
    assert len(sent) == 2
    assert not await repo.was_delivered(1, "tft", promotion_delivery_key(sent[0]))
    await restarted.cycle()
    assert len(sent) == 2


async def test_promotion_after_demotion_is_announced_again(setup):
    repo, source, _, poller = setup
    link = GameLink(1, 1, "tft", "a", "tag", "a")
    await repo.save_link(link)
    await poller.cycle()
    sent = []

    class DeduplicatingPublisher:
        async def publish(self, guild_id, game, batch):
            for promotion in batch.promotions:
                key = promotion_delivery_key(promotion)
                if not await repo.was_delivered(guild_id, game, key):
                    sent.append(promotion)
                    await repo.mark_delivered(guild_id, game, key)

    poller.publisher = DeduplicatingPublisher()
    source.rank = Rank(Tier.GOLD, "III", 0)
    await poller.cycle()
    source.rank = Rank(Tier.GOLD, "IV", 0)
    await poller.cycle()
    source.rank = Rank(Tier.GOLD, "III", 0)
    await poller.cycle()
    assert len(sent) == 2


async def test_delivery_cleanup_waits_for_snapshots_and_is_scoped(setup):
    repo, source, _, poller = setup
    link = GameLink(1, 1, "tft", "a", "tag", "a")
    await repo.save_link(link)
    await poller.cycle()
    await repo.mark_delivered(1, "tft", "pending")
    await repo.mark_delivered(2, "tft", "other")
    await repo.mark_delivered(1, "other", "other")
    save_snapshot = repo.save_snapshot

    async def fail_snapshot(*args):
        raise RuntimeError("snapshot failed")

    repo.save_snapshot = fail_snapshot
    with pytest.raises(RuntimeError):
        await poller.cycle()
    assert await repo.was_delivered(1, "tft", "pending")
    repo.save_snapshot = save_snapshot
    await poller.cycle()
    assert not await repo.was_delivered(1, "tft", "pending")
    assert await repo.was_delivered(2, "tft", "other")
    assert await repo.was_delivered(1, "other", "other")


async def test_stale_snapshot_writes_do_not_modify_replacement(setup):
    repo, _, _, _ = setup
    old = GameLink(1, 1, "tft", "a", "tag", "a")
    new = GameLink(1, 1, "tft", "b", "tag", "b")
    await repo.save_link(old)
    await repo.save_link(new)
    await repo.save_snapshot(old, {Q: Rank(Tier.GOLD, "IV", 0)}, ["old"], SnapshotUpdate(4))
    await repo.save_collector_snapshot(old, "test", "old")
    await repo.save_rank(old, Q, Rank(Tier.GOLD, "IV", 0))
    await repo.mark_match(old, "old2")
    assert not await repo.is_baselined(new)
    assert await repo.get_rank(new, Q) is None
    assert not await repo.was_match_processed(new, "old")
    assert not await repo.was_match_processed(new, "old2")
    assert (await repo.get_link(1, 1, "tft")).loss_streak == 0
    assert await repo.get_collector_snapshot(new, "test") is None


async def test_relink_during_query_discards_only_stale_player(setup):
    repo, source, publisher, poller = setup
    a = GameLink(1, 1, "tft", "a", "tag", "a")
    b = GameLink(1, 2, "tft", "b", "tag", "b")
    await repo.save_link(a)
    await repo.save_link(b)
    await poller.cycle()
    source.rank = Rank(Tier.GOLD, "III", 0)
    original = source.ranks

    async def relink(puuid, platform):
        if puuid == "a":
            await repo.save_link(GameLink(1, 1, "tft", "new", "tag", "new"))
        return await original(puuid, platform)

    source.ranks = relink
    await poller.cycle()
    assert [event.link.user_id for event in publisher.batches[-1].promotions] == [2]
    assert not await repo.is_baselined(a)
