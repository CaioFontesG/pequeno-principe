import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from pequeno_principe.bot.achievement_cards import STYLES, AchievementCardPresenter
from pequeno_principe.bot.achievement_publisher import DiscordAchievementPublisher
from pequeno_principe.bot.message_sink import DiscordMessageSink
from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    LinkedPlayer,
    Rarity,
)
from pequeno_principe.domain.cards import Card
from pequeno_principe.domain.rewards import claims_for_achievement_events
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.rewards import SQLiteRewardRepository
from pequeno_principe.ports.messages import Delivery, SendResult, SendStatus
from pequeno_principe.services.achievement_cycle import AchievementCycle
from pequeno_principe.services.batch_publisher import BatchPublisher
from pequeno_principe.services.batching import chunked
from pequeno_principe.services.rewards import RewardService


@pytest.fixture
async def rewards(tmp_path):
    db = Database(tmp_path / "rewards.db")
    await db.open()
    await db.migrate()
    clock = SimpleNamespace(now=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    yield RewardService(SQLiteRewardRepository(db), clock, ZoneInfo("UTC"))
    await db.close()


def data():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    player = LinkedPlayer(1, 2, "xbox", "p", "name", now)
    events = [
        AchievementEvent(
            AchievementKind.ACHIEVEMENT,
            player,
            str(i),
            now,
            "game",
            "J" * 400,
            "N" * 400,
            10,
            50.5,
            image_url="https://example.com/a.png",
        )
        for i in range(12)
    ]
    return now, player, events


def presenter(coins=None):
    return AchievementCardPresenter(
        SimpleNamespace(emoji="🎮", label="Xbox", unit="G"), "Jogador", "Jogo", coins
    )


def test_presenter_and_chunked():
    now, player, events = data()
    card = presenter({("xbox", 2, "0"): 20}).card(events[0])
    assert len(card.title) <= 256 and len(card.description) <= 4096
    assert "10 G" in card.title and "50,5%" in card.description and "+20 🪙" in card.description
    assert card.image_url == events[0].image_url
    completion = AchievementEvent(AchievementKind.COMPLETION, player, "done", now)
    assert presenter().card(completion).title == "🏆 100% concluído!"
    assert presenter().card(completion).standalone
    assert presenter().card(completion).color == STYLES[Rarity.LEGENDARY].color
    assert "continuação" in presenter().header(events, 1)
    long_presenter = AchievementCardPresenter(
        SimpleNamespace(emoji="🎮", label="Xbox", unit="G"), "A" * 4000, "J" * 4000, {}
    )
    assert len(long_presenter.header(events, 1)) <= 2000
    assert (
        presenter().card(AchievementEvent(AchievementKind.ACHIEVEMENT, player, "x", now)).title
        == "Conquista"
    )
    assert [len(batch) for batch in chunked(events, 10)] == [10, 2]
    with pytest.raises(ValueError):
        list(chunked(events, 0))


async def test_batch_resume_and_missing_channel():
    _, _, events = data()
    pending = list(events)
    send = AsyncMock(
        side_effect=[
            SendResult(SendStatus.SENT, 1),
            RuntimeError(),
            SendResult(SendStatus.SENT, 2),
            SendResult(SendStatus.NOT_CONFIGURED),
        ]
    )
    batches = BatchPublisher(SimpleNamespace(send=send))

    async def delivered(batch):
        for event in batch:
            pending.remove(event)

    with pytest.raises(RuntimeError):
        await batches.publish(1, "achievements", pending[:], presenter(), delivered)
    assert len(pending) == 2
    assert await batches.publish(1, "achievements", pending[:], presenter(), delivered)
    assert len(send.await_args.args[3]) == 2 and not pending
    assert (
        await batches.publish(1, "achievements", events, presenter(), delivered)
        is Delivery.NOT_CONFIGURED
    )

    pending[:] = events
    send.side_effect = [SendResult(SendStatus.SENT, 1), SendResult(SendStatus.UNAVAILABLE)]
    assert (
        await batches.publish(1, "achievements", pending[:], presenter(), delivered)
        is Delivery.PENDING
    )
    assert len(pending) == 2


async def test_discord_sink_embeds_and_serialization():
    _, _, events = data()
    order = []

    async def send(**kwargs):
        order.append("send")
        assert len(kwargs["content"]) <= 2000
        assert sum(len(e.title) + len(e.description) for e in kwargs["embeds"]) <= 6000
        assert kwargs["embeds"][0].thumbnail.url == events[0].image_url
        return SimpleNamespace(id=1)

    async def sleep(_):
        order.append("sleep-start")
        await asyncio.sleep(0)
        order.append("sleep-end")

    channel = SimpleNamespace(send=send)
    guild = SimpleNamespace(get_channel=lambda _: channel)
    sink = DiscordMessageSink(
        SimpleNamespace(get_guild=lambda _: guild),
        SimpleNamespace(get_channel=AsyncMock(return_value=1)),
        sleep=sleep,
    )
    cards = [presenter().card(event) for event in events[:10]]
    await asyncio.gather(*(sink.send(1, "achievements", "header", cards) for _ in range(2)))
    assert order == ["send", "sleep-start", "sleep-end"] * 2


async def test_cycle_resumes_and_rewards_are_idempotent(rewards):
    now, player, events = data()
    pending = list(events)

    async def mark(event):
        pending.remove(event)

    repo = SimpleNamespace(
        links=AsyncMock(return_value=[]),
        pending=AsyncMock(side_effect=lambda _: pending[:]),
        get_link=AsyncMock(return_value=player),
        mark_delivered=mark,
    )
    sink = SimpleNamespace(
        send=AsyncMock(
            side_effect=[
                SendResult(SendStatus.SENT, 1),
                RuntimeError(),
                SendResult(SendStatus.SENT, 2),
            ]
        )
    )
    platform = SimpleNamespace(emoji="🎮", label="Xbox", unit="G")
    bot = SimpleNamespace(get_guild=lambda _: None)
    publisher = DiscordAchievementPublisher(bot, None, platform, sink=sink)
    cycle = AchievementCycle(
        "xbox", None, repo, None, None, publisher, SimpleNamespace(now=lambda: now), rewards=rewards
    )
    await cycle.run()
    assert len(pending) == 2
    history = await rewards.history(1, 2)
    await cycle.run()
    assert not pending and len(sink.send.await_args.args[3]) == 2
    assert await rewards.history(1, 2) == history


async def test_cycle_presence_failure_and_skipped_check(monkeypatch):
    now, player, events = data()
    repo = SimpleNamespace(
        links=AsyncMock(return_value=[player]), pending=AsyncMock(return_value=events)
    )
    provider = SimpleNamespace(presences=AsyncMock(side_effect=[{"p": None}, RuntimeError()]))
    checks = iter([True, False, True])
    schedule = SimpleNamespace(
        forget_except=lambda ids: None,
        presence_due=lambda ts: next(checks),
        observe_presence=lambda presence, ts: None,
        due=lambda links, ts: [],
        attempted=lambda ids, ts: None,
    )
    playing = []
    monkeypatch.setattr(
        "pequeno_principe.services.achievement_cycle.session_ready",
        lambda session, current, now: playing.append(current) or False,
    )
    cycle = AchievementCycle(
        "xbox",
        provider,
        repo,
        None,
        None,
        None,
        SimpleNamespace(now=lambda: now),
        schedule=schedule,
    )
    cycle.play_together = SimpleNamespace(update=AsyncMock(return_value=[]))
    for _ in range(3):
        await cycle.run()
    assert playing == [None, None, events[0].title_name]
    assert provider.presences.await_count == 2


@pytest.mark.parametrize("platform,unit", [("xbox", "G"), ("steam", "")])
def test_rarity_styles(platform, unit):
    _, player, events = data()
    player = replace(player, platform=platform)
    event = replace(events[0], player=player, name="@everyone <@&1>", title_name="Jogo <@&1>")
    view = AchievementCardPresenter(
        SimpleNamespace(emoji="🎮", label=platform, unit=unit),
        "Jogador",
        "Jogo",
        {(platform, 2, "0"): 20},
    )
    common = view.card(replace(event, rarity_percentage=None))
    assert not common.standalone and common.color is None and common.image_url == event.image_url
    uncommon = view.card(replace(event, rarity_percentage=12.5))
    assert (
        uncommon.color and "12,5% dos jogadores" in uncommon.description and not uncommon.standalone
    )
    rare = view.card(replace(event, rarity_percentage=2.5))
    assert rare.standalone and rare.title.startswith("Conquista rara ·") and rare.hero_url is None
    assert (
        rare.image_url == event.image_url
        and ("Raridade", "2,5% dos jogadores", True) in rare.fields
    )
    assert ("Recompensa", "+20 moedas 🪙", True) in rare.fields
    legendary = view.card(
        replace(event, rarity_percentage=0.5, cover_url="https://example.com/cover")
    )
    assert legendary.standalone and legendary.title.startswith("Conquista lendária ·")
    assert (
        legendary.hero_url == "https://example.com/cover" and legendary.image_url == event.image_url
    )
    assert legendary.mention_user_ids == (2,) and "<@2>" in legendary.content
    assert "<@&1>" not in legendary.description and "<@&1>" not in legendary.fields[0][1]
    assert view.card(replace(event, rarity_percentage=0.5)).hero_url is None
    assert view.card(replace(event, rarity_percentage=0.5, image_url=None)).hero_url is None


async def test_mixed_batches_and_resume():
    _, _, events = data()
    events += [
        replace(events[0], key="rare", rarity_percentage=2),
        replace(events[0], key="legendary", rarity_percentage=0.5),
    ]
    pending = events[:]
    sink = SimpleNamespace(
        send=AsyncMock(
            side_effect=[SendResult(SendStatus.SENT, 1)] * 3
            + [SendResult(SendStatus.UNAVAILABLE), SendResult(SendStatus.SENT, 2)]
        )
    )
    publisher = BatchPublisher(sink)
    delivered_batches = []

    async def delivered(batch):
        delivered_batches.append(batch[:])
        for item in batch:
            pending.remove(item)

    assert await publisher.publish(1, "achievements", pending[:], presenter(), delivered)
    assert [len(batch) for batch in delivered_batches] == [10, 2, 1]
    assert [item.key for item in pending] == ["legendary"]
    assert await publisher.publish(1, "achievements", pending[:], presenter(), delivered)
    assert [len(batch) for batch in delivered_batches] == [10, 2, 1, 1]
    assert not pending


async def test_character_limit_and_allowed_mentions():
    sink = SimpleNamespace(send=AsyncMock(return_value=SendResult(SendStatus.SENT, 1)))
    view = SimpleNamespace(
        card=lambda item: Card(str(item), "x" * 3000), header=lambda batch, index: str(index)
    )
    delivered = AsyncMock()
    assert await BatchPublisher(sink).publish(1, "achievements", [1, 2, 3], view, delivered)
    assert [len(call.args[3]) for call in sink.send.await_args_list] == [1, 1, 1]
    assert all(
        sum(card.size for card in call.args[3]) <= 6000 for call in sink.send.await_args_list
    )

    _, _, events = data()
    event = replace(events[0], rarity_percentage=0.5, name="@everyone <@&1>")
    card = presenter().card(event)
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(get_channel=lambda _: channel)
    discord_sink = DiscordMessageSink(
        SimpleNamespace(get_guild=lambda _: guild),
        SimpleNamespace(get_channel=AsyncMock(return_value=1)),
        sleep=AsyncMock(),
    )
    await discord_sink.send(1, "achievements", card.content, [card])
    mentions = channel.send.await_args.kwargs["allowed_mentions"].to_dict()
    assert mentions == {"parse": [], "users": [2]}


async def test_description_metadata_and_long_batches():
    now, _, events = data()
    event = replace(
        events[0], name="Vitória *especial*", description="Faça *algo*", title_name="Jogo *novo*"
    )
    card = presenter().card(event)
    assert card.title.startswith(r"Vitória \*especial\* · 10 G")
    assert card.description == "*Faça \\*algo\\**\n50,5% dos jogadores"
    assert card.author.name == "Jogador" and card.footer == "Pequeno Príncipe • Xbox"
    assert card.timestamp == now
    long_events = [replace(item, description="*" * 300) for item in events[:10]]
    sink = SimpleNamespace(send=AsyncMock(return_value=SendResult(SendStatus.SENT, 1)))
    assert await BatchPublisher(sink).publish(
        1, "achievements", long_events, presenter(), AsyncMock()
    )
    assert len(sink.send.await_args_list) > 1
    assert all(
        sum(card.size for card in call.args[3]) <= 6000 for call in sink.send.await_args_list
    )


async def test_milestone_card():
    now, player, _ = data()
    event = AchievementEvent(AchievementKind.MILESTONE, player, "m", now, value=10000)
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(get_member=lambda _: SimpleNamespace(display_name="Jogador"))
    publisher = DiscordAchievementPublisher(
        SimpleNamespace(get_guild=lambda _: guild),
        SimpleNamespace(get_channel=AsyncMock(return_value=1)),
        SimpleNamespace(label="Xbox", unit="G"),
    )
    publisher.channel = AsyncMock(return_value=channel)
    assert await publisher.publish_milestone(event, {("xbox", 2, "m"): 100}) is Delivery.DONE
    sent = channel.send.await_args.kwargs
    embed = sent["embed"]
    assert embed.title == "🏆 Marco Xbox · 10.000 G"
    assert embed.description == "Jogador alcançou 10.000 de gamerscore."
    assert (embed.fields[0].name, embed.fields[0].value) == ("Recompensa", "+100 moedas 🪙")
    assert embed.author.name == "Jogador" and embed.footer.text == "Pequeno Príncipe • Xbox"
    assert embed.timestamp == now and embed.color.value == STYLES[Rarity.LEGENDARY].color
    assert sent["allowed_mentions"].to_dict() == {"parse": []}


@pytest.mark.parametrize("platform", ["xbox", "steam"])
async def test_completion_is_legendary_standalone_with_safe_mention(platform):
    now, player, _ = data()
    player = replace(player, platform=platform)
    event = AchievementEvent(
        AchievementKind.COMPLETION, player, "done", now, title_name="Jogo @everyone <@&1>"
    )
    view = AchievementCardPresenter(
        SimpleNamespace(emoji="🎮", label=platform, unit="G"), "Jogador", "Jogo", {}
    )
    card = view.card(event)
    assert card.standalone and card.color == STYLES[Rarity.LEGENDARY].color
    assert card.mention_user_ids == (player.user_id,)
    assert [claim.amount for claim in claims_for_achievement_events([event])] == [200]
    channel = SimpleNamespace(send=AsyncMock())
    sink = DiscordMessageSink(
        SimpleNamespace(get_guild=lambda _: SimpleNamespace(get_channel=lambda _: channel)),
        SimpleNamespace(get_channel=AsyncMock(return_value=1)),
        sleep=AsyncMock(),
    )
    assert await BatchPublisher(sink).publish(1, "achievements", [event], view, AsyncMock())
    sent = channel.send.await_args.kwargs
    assert sent["content"] == "<@2> concluiu 100% de um jogo!"
    assert len(sent["embeds"]) == 1
    assert sent["allowed_mentions"].to_dict() == {"parse": [], "users": [2]}
