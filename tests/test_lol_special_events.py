from dataclasses import replace

import pytest

from pequeno_principe.domain.game_events import SnapshotDiff
from pequeno_principe.domain.game_stats import GameLink, LolParticipant, Match, Queue
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.infra.lol_mappers import map_match
from pequeno_principe.services.game_events import LolMatchSummarizer, SnapshotEventEngine
from pequeno_principe.services.game_poller import GamePoller
from pequeno_principe.services.game_stats import GameLinkService

Q = Queue.RANKED_SOLO_5x5


@pytest.mark.parametrize(
    "queue_id,expected",
    [
        (450, "quadrakill"),
        (2400, "pentakill"),
        (0, None),
        (830, None),
        (870, None),
        (2000, None),
        (2010, None),
        (2020, None),
    ],
)
def test_play_events_by_queue(queue_id, expected):
    info = {
        "queueId": queue_id,
        "gameEndTimestamp": 100000000,
        "gameMode": "ARAM",
        "participants": [{"puuid": "p", "quadraKills": 1, "pentaKills": 1, "deaths": 10}],
    }
    if queue_id == 450:
        info["participants"][0]["pentaKills"] = 0
    if queue_id == 2400:
        info["participants"][0]["quadraKills"] = 0
    link = GameLink(1, 1, "lol", "A", "BR", "p", zoeira=True, loss_streak=2)
    engine = SnapshotEventEngine("lol", [Q], LolMatchSummarizer(clock=lambda: 100000))
    batch = engine.diff((SnapshotDiff(link, {}, {}, (map_match({"info": info}, "m"),)),))
    assert [e.kind for e in batch.lol_events] == ([expected] if expected else [])
    if expected:
        assert (batch.lol_events[0].queue_id, batch.lol_events[0].game_mode) == (queue_id, "ARAM")
    assert batch.matches == ()
    assert batch.snapshot_updates[0][1].loss_streak == 2


def test_match_timestamp_fallback_and_queue_name():
    from pequeno_principe.domain.lol_queues import queue_name

    mapped = map_match(
        {
            "info": {
                "queueId": 450,
                "gameStartTimestamp": 1000,
                "gameDuration": 60,
                "gameMode": "ARAM",
            }
        },
        "m",
    )
    assert (mapped.queue_id, mapped.game_mode, mapped.ended_at_ms) == (450, "ARAM", 61000)
    assert queue_name(450, None) == "ARAM"
    assert queue_name(9999, "NEW_MODE") == "NEW_MODE"
    assert queue_name(9999, None) == "Partida"


@pytest.mark.parametrize(
    "queue_id,mode,name",
    [(450, "ARAM", "ARAM"), (2400, "X", "ARAM: Caos"), (9999, "NEW_MODE", "NEW_MODE")],
)
async def test_multikill_card_shows_mode(queue_id, mode, name):
    from pequeno_principe.bot.lol_presenter import LolPresenter
    from pequeno_principe.domain.game_events import EventBatch, LolSpecialEvent

    link = GameLink(1, 1, "lol", "A", "BR", "p")
    event = LolSpecialEvent(link, "m", "quadrakill", 1, queue_id, mode)
    publications = [
        p async for p in LolPresenter(None).publications(EventBatch((), (), lol_events=(event,)))
    ]
    assert publications[0].cards[0].fields[0] == ("Fila", name.replace("_", chr(92) + "_"), True)


async def test_multikill_card_uses_credited_reward_and_optional_assets():
    from pequeno_principe.bot.lol_presenter import LolPresenter
    from pequeno_principe.domain.game_events import EventBatch, LolSpecialEvent

    class Names:
        async def resolve(self, kind, identifier):
            return "Ahri"

    class Assets:
        async def resolve(self, key):
            assert key.id == "103"
            return "https://example.org/ahri.png"

    link = GameLink(1, 1, "lol", "Jogador", "BR", "p")
    event = LolSpecialEvent(link, "m", "pentakill", 1, 450, "ARAM", "103", 1200, 100000)
    batch = EventBatch((), (), lol_events=(event,))
    presenter = LolPresenter(Names(), assets=Assets())
    post = [p async for p in presenter.publications(batch, {("lol", 1, "penta:m"): 100})][0]
    card = post.cards[0]
    assert post.keys == ("lol-event:1:m:pentakill",)
    assert card.title == "Pentakill · Ahri"
    assert card.image_url == "https://example.org/ahri.png"
    assert ("Recompensa", "+100 moedas", True) in card.fields
    assert ("Duração", "20:00", True) in card.fields
    assert card.timestamp.timestamp() == 100
    assert card.footer == "Pequeno Príncipe • LoL"
    assert post.author_users == (1,)
    no_reward = [p async for p in presenter.publications(batch)][0].cards[0]
    assert all(field[0] != "Recompensa" for field in no_reward.fields)
    quadra = replace(event, kind="quadrakill", champion_id=None, ended_at_ms=None)
    missing = [
        p
        async for p in LolPresenter(None).publications(
            EventBatch((), (), lol_events=(quadra,)), {("lol", 1, "penta:m"): 100}
        )
    ][0].cards[0]
    assert missing.title == "Quadrakill"
    assert missing.image_url is None and missing.timestamp is None
    assert all(field[0] != "Recompensa" for field in missing.fields)


async def test_old_aram_is_marked_processed(tmp_path):
    db = Database(tmp_path / "old.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteGameStats(db)
        link = GameLink(1, 1, "lol", "A", "BR", "p")
        await repo.save_link(link)

        class Source:
            async def ranks(self, *args):
                return {}

            async def match_ids(self, *args):
                return ["old"]

            async def match(self, *args):
                return map_match(
                    {
                        "info": {
                            "queueId": 450,
                            "gameEndTimestamp": 1,
                            "participants": [{"puuid": "p", "quadraKills": 1}],
                        }
                    },
                    "old",
                )

        class Publisher:
            batches = []

            async def publish(self, guild, game, batch):
                self.batches.append(batch)

        await repo.save_snapshot(link, {}, [])
        source, publisher = Source(), Publisher()
        poller = GamePoller(
            "lol",
            [Q],
            source,
            source,
            repo,
            SnapshotEventEngine("lol", [Q], LolMatchSummarizer(clock=lambda: 50000)),
            publisher,
        )
        await poller.cycle()
        assert publisher.batches[0].lol_events == ()
        assert await repo.was_match_processed(link, "old")
    finally:
        await db.close()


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
    assert batch.lol_events[-1].champion_id == "Ahri"
    assert batch.lol_events[-1].duration == 100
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
