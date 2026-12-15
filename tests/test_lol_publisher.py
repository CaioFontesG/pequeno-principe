from types import SimpleNamespace
from unittest.mock import AsyncMock

from test_tft_publisher import Repository

from pequeno_principe.bot.game_publisher import DiscordGamePublisher
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.domain.game_events import (
    EventBatch,
    LolMatchResult,
    LolSpecialEvent,
    Promotion,
    RankedMatchEvent,
)
from pequeno_principe.domain.game_stats import (
    Achievement,
    GameLink,
    LolParticipant,
    Mastery,
    Queue,
    Rank,
    Tier,
)


async def test_lol_publications_and_deduplication():
    repo = Repository()
    repo.channels.update({(1, "lol"): 1, (1, "achievements"): 2})
    channels = {i: SimpleNamespace(send=AsyncMock()) for i in (1, 2)}
    guild = SimpleNamespace(get_channel=channels.get)
    names = SimpleNamespace(resolve=AsyncMock(return_value="Ahri"))
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: guild), repo, LolPresenter(names)
    )
    link = GameLink(1, 2, "lol", "Jogador", "BR", "p", zoeira=True)
    other = GameLink(1, 3, "lol", "Amigo", "BR", "q")
    participant = LolParticipant("p", "103", True, 10, 2, 5, 120, 10000, 20, 1200, 1, 0, 100)
    result = LolMatchResult(link, participant, 20)
    match = RankedMatchEvent(
        "lol", 1, Queue.RANKED_SOLO_5x5, "BR1_1", (result, LolMatchResult(other, participant, None))
    )
    promotion = Promotion(
        link, Queue.RANKED_SOLO_5x5, Rank(Tier.DIAMOND, "I", 90), Rank(Tier.MASTER, None, 10), True
    )
    batch = EventBatch(
        (promotion,),
        (match,),
        (
            (
                link,
                (
                    Achievement(1, "Desafio", "GOLD", None),
                    Achievement(2, "Outro", "SILVER", "Título"),
                ),
            ),
        ),
        ((link, (Mastery(103, 10, 200),)),),
        (
            LolSpecialEvent(link, "BR1_1", "pentakill", 1),
            LolSpecialEvent(link, "BR1_1", "zero_kills", 10),
        ),
    )
    await publisher.publish(1, "lol", batch)
    await publisher.publish(1, "lol", batch)
    assert channels[2].send.await_count == 4
    assert channels[1].send.await_count == 2
    messages = [call.kwargs["embed"] for call in channels[1].send.await_args_list]
    summary = next(message for message in messages if message.fields)
    assert "MVP do grupo" in summary.fields[0].value
    assert "Ahri" in summary.fields[0].value and "+20 PdL" in summary.fields[0].value
    mentions = [
        call.kwargs["allowed_mentions"].to_dict() for call in channels[2].send.await_args_list
    ]
    assert sum(item.get("users") == [2] for item in mentions) == 1
    assert all(not item.get("roles") and not item.get("everyone") for item in mentions)


async def test_lol_match_batches_respect_embed_limits():
    repo = Repository()
    repo.channels[1, "lol"] = 1
    channel = SimpleNamespace(send=AsyncMock())
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: SimpleNamespace(get_channel=lambda _: channel)),
        repo,
        LolPresenter(SimpleNamespace(resolve=AsyncMock(return_value="Ahri"))),
    )
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    p = LolParticipant("p", "103", False, 1, 2, 3, 100, 200, 10, 1200, 0, 0, 100)
    matches = tuple(
        RankedMatchEvent("lol", 1, Queue.RANKED_SOLO_5x5, str(i), (LolMatchResult(link, p, None),))
        for i in range(45)
    )
    await publisher.publish(1, "lol", EventBatch((), matches))
    assert channel.send.await_count == 3
    assert all(
        len(call.kwargs["embed"]) <= 6000 and len(call.kwargs["embed"].fields) <= 25
        for call in channel.send.await_args_list
    )


async def test_mixed_cards_and_delivery_keys():
    repo = Repository()
    repo.channels[1, "achievements"] = 1
    channel = SimpleNamespace(send=AsyncMock())
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: SimpleNamespace(get_channel=lambda _: channel)),
        repo,
        LolPresenter(None),
    )
    publisher.batches.sink.spacing = 0
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    batch = EventBatch(
        (),
        (),
        achievements=(
            (
                link,
                (
                    Achievement(1, "Comum", "GOLD", None),
                    Achievement(2, "Incomum", "PLATINUM", None),
                    Achievement(3, "Rara", "DIAMOND", None),
                    Achievement(4, "Lendária", "CHALLENGER", None),
                ),
            ),
        ),
    )
    await publisher.publish(1, "lol", batch)
    await publisher.publish(1, "lol", batch)
    calls = channel.send.await_args_list
    assert [len(call.kwargs["embeds"]) for call in calls] == [2, 1, 1]
    assert [embed.color.value for embed in calls[1].kwargs["embeds"]] == [0x9B59B6]
    assert calls[2].kwargs["allowed_mentions"].to_dict()["users"] == [2]
    assert calls[0].kwargs["allowed_mentions"].to_dict()["users"] == []
