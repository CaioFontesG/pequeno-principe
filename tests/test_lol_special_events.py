from dataclasses import replace

from pequeno_principe.domain.game_events import SnapshotDiff
from pequeno_principe.domain.game_stats import GameLink, LolParticipant, Match, Queue
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.services.game_events import LolMatchSummarizer, SnapshotEventEngine
from pequeno_principe.services.game_poller import GamePoller
from pequeno_principe.services.game_stats import GameLinkService

Q = Queue.RANKED_SOLO_5x5


def match(mid, win=False, kills=0, deaths=10, penta=0, quadra=0):
    player = LolParticipant("p", "Ahri", win, kills, deaths, 0, 0, 0, 0, 100, penta, quadra, 1)
    return Match(mid, (player,), Q)


def test_special_events_require_opt_in_and_follow_chronological_order():
    engine = SnapshotEventEngine("lol", [Q], LolMatchSummarizer())
    link = GameLink(1, 1, "lol", "A", "BR", "p", zoeira=True, loss_streak=2)
    matches = (match("new", win=True, kills=2, deaths=0, penta=1, quadra=2), match("old"))
    batch = engine.diff((SnapshotDiff(link, {}, {}, matches),))
    assert [(e.match_id, e.kind, e.value) for e in batch.lol_events] == [
        ("old", "zero_kills", 10),
        ("old", "loss_streak", 3),
        ("new", "pentakill", 1),
        ("new", "quadrakill", 2),
    ]
    assert batch.snapshot_updates[0][1].loss_streak == 0
    disabled = replace(link, zoeira=False)
    batch = engine.diff((SnapshotDiff(disabled, {}, {}, matches),))
    assert [event.kind for event in batch.lol_events] == ["pentakill", "quadrakill"]


async def test_link_and_atomic_streak_after_successful_publication(tmp_path):
    db = Database(tmp_path / "game.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteGameStats(db)

        class Source:
            ids = []

            async def account(self, *args):
                return "p"

            async def ranks(self, *args):
                return {}

            async def match_ids(self, *args):
                return self.ids

            async def match(self, mid, *args):
                return match(mid)

        class Publisher:
            fail = False
            batches = []

            async def publish(self, guild, game, batch):
                self.batches.append(batch)
                if self.fail:
                    raise RuntimeError("falha")

        source, publisher = Source(), Publisher()
        service = GameLinkService(source, repo, "lol")
        await service.link(1, 1, "A", "BR", zoeira=True)
        assert (await repo.get_link(1, 1, "lol")).zoeira is True
        poller = GamePoller(
            "lol",
            [Q],
            source,
            source,
            repo,
            SnapshotEventEngine("lol", [Q], LolMatchSummarizer()),
            publisher,
        )
        await poller.cycle()
        source.ids = ["3", "2", "1"]
        publisher.fail = True
        await poller.cycle()
        assert (await repo.get_link(1, 1, "lol")).loss_streak == 0
        assert not await repo.was_match_processed(await repo.get_link(1, 1, "lol"), "3")
        publisher.fail = False
        await poller.cycle()
        assert (await repo.get_link(1, 1, "lol")).loss_streak == 3
        assert any(e.kind == "loss_streak" for e in publisher.batches[-1].lol_events)
        await service.link(2, 1, "A", "BR")
        assert not (await repo.get_link(2, 1, "lol")).zoeira
    finally:
        await db.close()
