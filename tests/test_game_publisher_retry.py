import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest
from test_tft_publisher import Repository

from pequeno_principe.bot.game_publisher import DiscordGamePublisher, Publication
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.domain.cards import Card
from pequeno_principe.domain.game_events import (
    EventBatch,
    LolSpecialEvent,
    MatchResult,
    RankedMatchEvent,
)
from pequeno_principe.domain.game_stats import GameLink, Queue
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.message_deliveries import SQLiteDeliveryLedger


@pytest.fixture
async def ledger(tmp_path):
    db = Database(tmp_path / "ledger.db")
    await db.open()
    await db.migrate()
    yield SQLiteDeliveryLedger(db)
    await db.close()


@pytest.mark.parametrize("kind", ["lol_match", "quadra", "penta", "tft_win"])
async def test_unavailable_cards_raise_and_retry_with_real_ledger(ledger, kind):
    repo = Repository()
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(get_channel=lambda _: channel)
    bot = SimpleNamespace(get_guild=lambda _: guild, user=None)
    repo.channels[1, "achievements"] = 1
    repo.channels[1, "lol"] = 1
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    if kind == "lol_match":
        from pequeno_principe.domain.game_events import LolMatchResult
        from pequeno_principe.domain.game_stats import LolParticipant

        participant = LolParticipant("p", "103", True, 1, 2, 3, 100, 200, 10, 1200, 0, 0, 100)
        match = RankedMatchEvent(
            "lol", 1, Queue.RANKED_SOLO_5x5, "a", (LolMatchResult(link, participant, None),)
        )
        batch = EventBatch((), (match,))
    elif kind == "tft_win":
        link = GameLink(1, 2, "tft", "Nome", "BR", "p")
        match = RankedMatchEvent(
            "tft", 1, Queue.RANKED_TFT, "a", (MatchResult(link, 1, 8, (), (), None),)
        )
        batch = EventBatch((), (match,))
    else:
        event = LolSpecialEvent(link, "a", "quadrakill" if kind == "quadra" else "pentakill", 1)
        batch = EventBatch((), (), lol_events=(event,))
    names = SimpleNamespace(resolve=AsyncMock(return_value="Ahri"))
    presenter = TftPresenter(names) if kind == "tft_win" else LolPresenter(names)
    publisher = DiscordGamePublisher(bot, repo, presenter, ledger)
    publisher.batches.sink.spacing = 0
    publisher.batches.sink.find = AsyncMock(return_value=None)
    response = SimpleNamespace(status=403, reason="Forbidden")
    channel.send.side_effect = [
        discord.Forbidden(response, "sem permissão"),
        SimpleNamespace(id=10),
    ]
    with pytest.raises(RuntimeError, match="pendente"):
        await publisher.publish(1, link.game, batch)
    assert not repo.deliveries
    await publisher.publish(1, link.game, batch)
    assert repo.deliveries
    assert (
        channel.send.await_args_list[0].kwargs["nonce"]
        == channel.send.await_args_list[1].kwargs["nonce"]
    )


async def test_partial_failure_keeps_match_batches_stable(ledger):
    repo = Repository()
    repo.channels[1, "lol"] = 1
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(get_channel=lambda _: channel)
    bot = SimpleNamespace(get_guild=lambda _: guild, user=None)
    posts = [
        Publication(
            "lol",
            (key,),
            "",
            "",
            cards=tuple(Card(f"{key}-{i}", "x") for i in range(count)),
            card_users=tuple(range(count)),
        )
        for key, count in (("A", 9), ("B", 2))
    ]

    class Presenter:
        async def publications(self, batch):
            for post in posts:
                yield post

    publisher = DiscordGamePublisher(bot, repo, Presenter(), ledger)
    publisher.batches.sink.spacing = 0
    publisher.batches.sink.find = AsyncMock(return_value=None)
    response = SimpleNamespace(status=403, reason="Forbidden")
    channel.send.side_effect = [SimpleNamespace(id=i) for i in range(10, 19)] + [
        discord.Forbidden(response, "sem permissão"),
        SimpleNamespace(id=20),
        SimpleNamespace(id=21),
    ]
    with pytest.raises(RuntimeError, match="pendente"):
        await publisher.publish(1, "lol", None)
    assert repo.deliveries == {(1, "lol", f"A:player:{i}") for i in range(9)}
    await publisher.publish(1, "lol", None)
    calls = channel.send.await_args_list
    assert all(len(call.kwargs["embeds"]) == 1 for call in calls)
    assert calls[9].kwargs["nonce"] == calls[10].kwargs["nonce"]
    assert calls[0].kwargs["nonce"] != calls[9].kwargs["nonce"]
    assert all(
        call.kwargs["embeds"][-1].footer.text.endswith("#" + call.kwargs["nonce"][:6])
        for call in calls
    )
    assert repo.deliveries == {(1, "lol", f"A:player:{i}") for i in range(9)} | {
        (1, "lol", f"B:player:{i}") for i in range(2)
    }


@pytest.mark.parametrize("game", ["lol", "tft"])
async def test_new_player_after_delivery_write_failure_does_not_resend(ledger, game):
    repo = Repository()
    repo.channels[1, game] = 1
    channel = SimpleNamespace(
        send=AsyncMock(side_effect=[SimpleNamespace(id=1), SimpleNamespace(id=2)])
    )
    guild = SimpleNamespace(get_channel=lambda _: channel)
    bot = SimpleNamespace(get_guild=lambda _: guild, user=None)
    players = [1]

    class Presenter:
        async def publications(self, batch):
            yield Publication(
                game,
                ("match:m",),
                "",
                "",
                cards=tuple(Card(str(i), "x") for i in players),
                card_users=tuple(players),
            )

    original = repo.mark_delivered
    repo.mark_delivered = AsyncMock(side_effect=[RuntimeError("write failed"), None, None])
    publisher = DiscordGamePublisher(bot, repo, Presenter(), ledger)
    publisher.batches.sink.spacing = 0
    with pytest.raises(RuntimeError, match="write failed"):
        await publisher.publish(1, game, None)
    players.append(2)
    await publisher.publish(1, game, None)
    assert [c.kwargs["embeds"][0].title for c in channel.send.await_args_list] == ["1", "2"]
    repo.mark_delivered = original


@pytest.mark.parametrize(
    "game,key,channel_key",
    [("lol", "match:m", "lol"), ("tft", "match:m", "tft"), ("tft", "win:match:m", "achievements")],
)
async def test_old_composite_ledger_and_later_player(ledger, game, key, channel_key):
    repo = Repository()
    repo.channels[1, channel_key] = 1
    channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=22)))
    guild = SimpleNamespace(get_channel=lambda _: channel)
    players = [1, 2]

    class Presenter:
        async def publications(self, batch):
            yield Publication(
                channel_key,
                (key,),
                "",
                "",
                cards=tuple(Card(str(i), "x") for i in players),
                card_users=tuple(players),
            )

    payload = f"1|{channel_key}|{key}:player:1|{key}:player:2"
    old_key = hashlib.sha256(payload.encode()).hexdigest()
    await ledger.begin(1, channel_key, old_key, old_key[:25])
    await ledger.confirm(1, channel_key, old_key, 21)
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: guild, user=None), repo, Presenter(), ledger
    )
    publisher.batches.sink.spacing = 0
    await publisher.publish(1, game, None)
    assert channel.send.await_count == 0
    players.append(3)
    await publisher.publish(1, game, None)
    assert [call.kwargs["embeds"][0].title for call in channel.send.await_args_list] == ["3"]
    assert repo.deliveries == {(1, game, f"{key}:player:{i}") for i in players}


@pytest.mark.parametrize(
    "game,key", [("lol", "match:m"), ("tft", "match:m"), ("tft", "win:match:m")]
)
async def test_old_global_marker_blocks_all_players(ledger, game, key):
    repo = Repository()
    repo.channels[1, game] = 1
    await repo.mark_delivered(1, game, key)
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(get_channel=lambda _: channel)

    class Presenter:
        async def publications(self, batch):
            yield Publication(
                game, (key,), "", "", cards=(Card("a", "x"), Card("b", "x")), card_users=(1, 2)
            )

    await DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: guild, user=None), repo, Presenter(), ledger
    ).publish(1, game, None)
    channel.send.assert_not_awaited()


@pytest.mark.parametrize(
    "game,key", [("lol", "match:m"), ("tft", "match:m"), ("tft", "win:match:m")]
)
async def test_player_discovered_after_success_is_published(ledger, game, key):
    repo = Repository()
    repo.channels[1, game] = 1
    channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=1)))
    guild = SimpleNamespace(get_channel=lambda _: channel)
    players = [1]

    class Presenter:
        async def publications(self, batch):
            yield Publication(
                game,
                (key,),
                "",
                "",
                cards=tuple(Card(str(i), "x") for i in players),
                card_users=tuple(players),
            )

    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: guild, user=None), repo, Presenter(), ledger
    )
    publisher.batches.sink.spacing = 0
    await publisher.publish(1, game, None)
    players.append(2)
    await publisher.publish(1, game, None)
    await publisher.publish(1, game, None)
    assert [call.kwargs["embeds"][0].title for call in channel.send.await_args_list] == ["1", "2"]
    assert repo.deliveries == {(1, game, f"{key}:player:{i}") for i in players}


async def test_two_standalone_challenges_are_both_sent(ledger):
    repo = Repository()
    repo.channels[1, "achievements"] = 1
    channel = SimpleNamespace(
        send=AsyncMock(side_effect=[SimpleNamespace(id=1), SimpleNamespace(id=2)])
    )
    guild = SimpleNamespace(get_channel=lambda _: channel)

    class Presenter:
        async def publications(self, batch):
            yield Publication(
                "achievements",
                ("challenges:2:chunk",),
                "",
                "",
                cards=(
                    Card("primeiro", "x", standalone=True),
                    Card("segundo", "x", standalone=True),
                ),
                author_users=(2, 2),
            )

    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: guild, user=None), repo, Presenter(), ledger
    )
    publisher.batches.sink.spacing = 0
    await publisher.publish(1, "lol", None)
    assert [c.kwargs["embeds"][0].title for c in channel.send.await_args_list] == [
        "primeiro",
        "segundo",
    ]
