from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_tft_publisher import Repository

from pequeno_principe.bot.game_publisher import DiscordGamePublisher
from pequeno_principe.bot.lol_presenter import LolPresenter, match_card
from pequeno_principe.domain.cards import CardAuthor
from pequeno_principe.domain.game_assets import AssetKey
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
    member = SimpleNamespace(
        display_name="Apelido", display_avatar=SimpleNamespace(url="https://example.com/avatar.png")
    )
    guild = SimpleNamespace(
        get_channel=channels.get, get_member=lambda user_id: member if user_id == 2 else None
    )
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
    cards = next(
        call.kwargs["embeds"]
        for call in channels[1].send.await_args_list
        if "embeds" in call.kwargs
    )
    assert len(cards) == 2
    assert cards[0].title == "Vitória · Ahri"
    assert cards[0].author.name == "Apelido"
    assert cards[0].author.icon_url == "https://example.com/avatar.png"
    assert cards[1].author.name == "Amigo" and cards[1].author.icon_url is None
    assert {field.name: field.value for field in cards[0].fields}["PdL"] == "+20"
    assert {field.name: field.value for field in cards[0].fields}["MVP do grupo"] == "Apelido"
    assert all(field.name != "PdL" for field in cards[1].fields)
    mentions = [
        call.kwargs["allowed_mentions"].to_dict() for call in channels[2].send.await_args_list
    ]
    assert sum(item.get("users") == [2] for item in mentions) == 1
    assert all(not item.get("roles") and not item.get("everyone") for item in mentions)


@pytest.mark.parametrize("outcome", ["https://example.com/ahri.png", None, RuntimeError("falha")])
async def test_match_champion_image_falls_back_without_interrupting_publication(outcome):
    repo = Repository()
    repo.channels[1, "lol"] = 1
    channel = SimpleNamespace(send=AsyncMock())
    assets = SimpleNamespace(resolve=AsyncMock())
    if isinstance(outcome, Exception):
        assets.resolve.side_effect = outcome
    else:
        assets.resolve.return_value = outcome
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: SimpleNamespace(get_channel=lambda _: channel)),
        repo,
        LolPresenter(SimpleNamespace(resolve=AsyncMock(return_value="Ahri")), assets=assets),
    )
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    participant = LolParticipant("p", "103", True, 1, 2, 3, 100, 200, 10, 1200, 0, 0, 100)
    match = RankedMatchEvent(
        "lol", 1, Queue.RANKED_SOLO_5x5, "m", (LolMatchResult(link, participant, None),)
    )
    await publisher.publish(1, "lol", EventBatch((), (match,)))
    assets.resolve.assert_awaited_once_with(AssetKey("lol_champion", "103"))
    card = channel.send.await_args.kwargs["embeds"][0]
    assert card.thumbnail.url == (outcome if isinstance(outcome, str) else None)


async def test_champion_image_timeout_preserves_completed_results():
    import asyncio

    from pequeno_principe.services.lol_assets import champion_images

    async def resolve(key):
        if key.id == "slow":
            await asyncio.Event().wait()
        return "https://example.com/ahri.png"

    match = SimpleNamespace(
        results=[SimpleNamespace(participant=SimpleNamespace(champion=c)) for c in ("103", "slow")]
    )
    images = await champion_images((match,), SimpleNamespace(resolve=resolve), budget=0.01)
    assert images == {"103": "https://example.com/ahri.png"}


async def test_lol_match_batches_respect_embed_limits():
    repo = Repository()
    repo.channels[1, "lol"] = 1
    channel = SimpleNamespace(send=AsyncMock())
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: SimpleNamespace(get_channel=lambda _: channel)),
        repo,
        LolPresenter(SimpleNamespace(resolve=AsyncMock(return_value="Ahri"))),
    )
    publisher.batches.sink.spacing = 0
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    p = LolParticipant("p", "103", False, 1, 2, 3, 100, 200, 10, 1200, 0, 0, 100)
    matches = tuple(
        RankedMatchEvent("lol", 1, Queue.RANKED_SOLO_5x5, str(i), (LolMatchResult(link, p, None),))
        for i in range(45)
    )
    await publisher.publish(1, "lol", EventBatch((), matches))
    assert channel.send.await_count == 45
    assert all(
        len(call.kwargs["embeds"]) <= 10
        and sum(len(embed) for embed in call.kwargs["embeds"]) <= 6000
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


def test_match_card_optional_data_and_zero_delta():
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    p = LolParticipant("p", "Ahri", False, 1, 2, 3, 120, 17970, 15, 1872, 0, 0, 100)
    result = LolMatchResult(link, p, 0)
    match = RankedMatchEvent("lol", 1, Queue.RANKED_FLEX_SR, "m", (result,), 440, None, 1000)
    card = match_card(match, result, "Ahri", CardAuthor("Nome"))
    assert (card.title, card.description, card.color) == (
        "Derrota · Ahri",
        "Flex · 31:12",
        0xE74C3C,
    )
    assert dict((name, value) for name, value, _ in card.fields)["PdL"] == "+0"
    assert card.timestamp == datetime.fromtimestamp(1, UTC)
    assert card.footer == "Pequeno Príncipe • LoL"
    assert card.author.icon_url is None


def test_match_card_uses_shared_theme(monkeypatch):
    from pequeno_principe.bot import card_theme

    monkeypatch.setattr(card_theme, "DEFEAT", 12345)
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    p = LolParticipant("p", "Ahri", False, 1, 2, 3, 120, 100, 15, 1200, 0, 0, 100)
    result = LolMatchResult(link, p, None)
    match = RankedMatchEvent("lol", 1, Queue.RANKED_FLEX_SR, "m", (result,))
    assert match_card(match, result, "Ahri", CardAuthor("Nome")).color == 12345
