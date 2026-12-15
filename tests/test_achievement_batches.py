import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from pequeno_principe.bot.achievement_cards import AchievementCardPresenter
from pequeno_principe.bot.achievement_publisher import DiscordAchievementPublisher
from pequeno_principe.bot.message_sink import DiscordMessageSink
from pequeno_principe.domain.achievements import AchievementEvent, AchievementKind, LinkedPlayer
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.rewards import SQLiteRewardRepository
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
            0.5,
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
    assert len(card.title) <= 150 and len(card.description) <= 300
    assert "10 G" in card.description and "💎" in card.description and "+20 🪙" in card.description
    assert card.image_url == events[0].image_url
    completion = AchievementEvent(AchievementKind.COMPLETION, player, "done", now)
    assert presenter().card(completion).title == "🏆 100% concluído!"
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
    send = AsyncMock(side_effect=[True, RuntimeError(), True, False])
    batches = BatchPublisher(SimpleNamespace(send=send))

    async def delivered(batch):
        for event in batch:
            pending.remove(event)

    with pytest.raises(RuntimeError):
        await batches.publish(1, "achievements", pending[:], presenter(), delivered)
    assert len(pending) == 2
    assert await batches.publish(1, "achievements", pending[:], presenter(), delivered)
    assert len(send.await_args.args[3]) == 2 and not pending
    assert not await batches.publish(1, "achievements", events, presenter(), delivered)

    pending[:] = events
    send.side_effect = [True, False]
    assert await batches.publish(1, "achievements", pending[:], presenter(), delivered)
    assert len(pending) == 2


async def test_discord_sink_embeds_and_serialization():
    _, _, events = data()
    order = []

    async def send(**kwargs):
        order.append("send")
        assert len(kwargs["content"]) <= 2000
        assert sum(len(e.title) + len(e.description) for e in kwargs["embeds"]) <= 6000
        assert kwargs["embeds"][0].thumbnail.url == events[0].image_url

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
    sink = SimpleNamespace(send=AsyncMock(side_effect=[True, RuntimeError(), True]))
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
