from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from pequeno_principe.bot.achievement_publisher import DiscordAchievementPublisher
from pequeno_principe.bot.features.economy import Economy
from pequeno_principe.bot.game_publisher import DiscordGamePublisher
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    AchievementSession,
    LinkedPlayer,
)
from pequeno_principe.domain.game_events import (
    EventBatch,
    LolSpecialEvent,
    MatchResult,
    RankedMatchEvent,
)
from pequeno_principe.domain.game_stats import Achievement, GameLink, Queue
from pequeno_principe.domain.rewards import RewardClaim
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.rewards import SQLiteRewardRepository
from pequeno_principe.ports.messages import Delivery
from pequeno_principe.services.achievement_cycle import AchievementCycle
from pequeno_principe.services.game_rewards import GameRewardPublisher
from pequeno_principe.services.lol_collectors import ChallengeCollector
from pequeno_principe.services.rewards import RewardService


@pytest.fixture
async def rewards(tmp_path):
    db = Database(tmp_path / "wiring.db")
    await db.open()
    await db.migrate()
    clock = SimpleNamespace(now=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    yield RewardService(SQLiteRewardRepository(db), clock, ZoneInfo("UTC"))
    await db.close()


@pytest.mark.parametrize("kind", [AchievementKind.ACHIEVEMENT, AchievementKind.MILESTONE])
async def test_cycle_retry_and_no_channel(rewards, kind):
    player = LinkedPlayer(1, 2, "xbox", "p", "name", rewards.clock.now())
    event = AchievementEvent(
        kind, player, "key", rewards.clock.now(), title_name="Game", rarity_percentage=2, value=1000
    )
    repo = SimpleNamespace(
        links=AsyncMock(return_value=[]),
        pending=AsyncMock(return_value=[event]),
        get_link=AsyncMock(return_value=event.player),
        mark_delivered=AsyncMock(),
    )
    method = AsyncMock(side_effect=[RuntimeError("send"), Delivery.NOT_CONFIGURED])
    publisher = SimpleNamespace(publish_session=method, publish_milestone=method)
    cycle = AchievementCycle(
        "xbox", None, repo, None, None, publisher, rewards.clock, rewards=rewards
    )
    await cycle.run()
    repo.mark_delivered.assert_not_awaited()
    await cycle.run()
    repo.mark_delivered.assert_awaited_once_with(event)
    assert [e.amount for e in await rewards.history(1, 2)] == [
        20 if kind == AchievementKind.ACHIEVEMENT else 100
    ]
    assert method.await_args_list[0].args[1] == method.await_args_list[1].args[1]


@pytest.mark.parametrize("kind", [AchievementKind.ACHIEVEMENT, AchievementKind.MILESTONE])
async def test_cycle_award_failure_does_not_publish_or_deliver(rewards, kind):
    player = LinkedPlayer(1, 2, "xbox", "p", "name", rewards.clock.now())
    event = AchievementEvent(kind, player, "key", rewards.clock.now(), rarity_percentage=2)
    repo = SimpleNamespace(
        links=AsyncMock(return_value=[]),
        pending=AsyncMock(return_value=[event]),
        get_link=AsyncMock(return_value=event.player),
        mark_delivered=AsyncMock(),
    )
    publisher = SimpleNamespace(publish_session=AsyncMock(), publish_milestone=AsyncMock())
    rewards.repository.award = AsyncMock(side_effect=RuntimeError("db"))
    await AchievementCycle(
        "xbox", None, repo, None, None, publisher, rewards.clock, rewards=rewards
    ).run()
    publisher.publish_session.assert_not_awaited()
    publisher.publish_milestone.assert_not_awaited()
    repo.mark_delivered.assert_not_awaited()


@pytest.mark.parametrize("game", ["tft", "lol"])
async def test_game_no_channel_and_retry(rewards, game):
    link = GameLink(1, 2, game, "Name", "BR", "p")
    if game == "tft":
        match = RankedMatchEvent(
            game, 1, Queue.RANKED_TFT, "m", (MatchResult(link, 1, 8, (), (), None),)
        )
        batch, presenter, amount = EventBatch((), (match,)), TftPresenter(None), 30
    else:
        batch = EventBatch((), (), lol_events=(LolSpecialEvent(link, "m", "pentakill", 1),))
        presenter, amount = LolPresenter(None), 100
    channels = SimpleNamespace(get_channel=AsyncMock(return_value=None))
    publisher = DiscordGamePublisher(SimpleNamespace(get_guild=lambda _: None), channels, presenter)
    publisher = GameRewardPublisher(publisher, rewards)
    await publisher.publish(1, game, batch)
    await publisher.publish(1, game, batch)
    assert [e.amount for e in await rewards.history(1, 2)] == [amount]


@pytest.mark.parametrize("queue_id,mode", [(450, "ARAM"), (2400, "ARAM")])
async def test_multikill_rewards_are_queue_independent_and_capped(rewards, queue_id, mode):
    from pequeno_principe.domain.rewards import claims_for_game_batch

    link = GameLink(1, 2, "lol", "Name", "BR", "p")
    events = tuple(
        LolSpecialEvent(link, str(i), kind, 1, queue_id, mode)
        for i, kind in enumerate(("pentakill", "quadrakill", "pentakill", "pentakill", "pentakill"))
    )
    batch = EventBatch((), (), lol_events=events)
    claims = claims_for_game_batch("lol", 1, batch, 2026)
    assert [claim.amount for claim in claims] == [100, 100, 100, 100]
    assert [claim.key for claim in claims] == ["penta:0", "penta:2", "penta:3", "penta:4"]
    await rewards.award(claims)
    await rewards.award(claims)
    assert sum(entry.amount for entry in await rewards.history(1, 2)) == 300


async def test_game_award_failure_does_not_publish(rewards):
    publisher = SimpleNamespace(publish=AsyncMock())
    rewards.repository.award = AsyncMock(side_effect=RuntimeError("db"))
    link = GameLink(1, 2, "tft", "Name", "BR", "p")
    match = RankedMatchEvent(
        "tft", 1, Queue.RANKED_TFT, "m", (MatchResult(link, 1, 8, (), (), None),)
    )
    with pytest.RaisesGroup(RuntimeError, match="Falha ao conceder recompensas"):
        await GameRewardPublisher(publisher, rewards).publish(1, "tft", EventBatch((), (match,)))
    publisher.publish.assert_not_awaited()


async def test_challenge_collector_level_change_and_title_only(rewards):
    link = GameLink(1, 2, "lol", "Name", "BR", "p")
    provider = SimpleNamespace(achievements=AsyncMock())
    collector = ChallengeCollector(provider)
    provider.achievements.return_value = (
        Achievement(1, "A", "GOLD", "old"),
        Achievement(2, "B", "PLATINUM", "old"),
    )
    baseline = (await collector.collect(link, None)).snapshot
    provider.achievements.return_value = (
        Achievement(1, "A", "PLATINUM", "old"),
        Achievement(2, "B", "PLATINUM", "new"),
    )
    result = await collector.collect(link, baseline)
    changes, levels = result.achievements, result.challenge_level_changes
    assert levels == {(2, 1, "PLATINUM")}
    batch = EventBatch((), (), ((link, changes),), challenge_level_changes=frozenset(levels))
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: None),
        SimpleNamespace(get_channel=AsyncMock(return_value=None)),
        LolPresenter(None),
    )
    publisher = GameRewardPublisher(publisher, rewards)
    await publisher.publish(1, "lol", batch)
    assert [e.amount for e in await rewards.history(1, 2)] == [30]


@pytest.mark.parametrize("game", ["tft", "lol"])
async def test_game_send_failure_retry(rewards, game):
    link = GameLink(1, 2, game, "Name", "BR", "p")
    if game == "tft":
        match = RankedMatchEvent(
            game, 1, Queue.RANKED_TFT, "m", (MatchResult(link, 1, 8, (), (), None),)
        )
        batch, presenter, amount = EventBatch((), (match,)), TftPresenter(None), 30
    else:
        batch = EventBatch((), (), lol_events=(LolSpecialEvent(link, "m", "pentakill", 1),))
        presenter, amount = LolPresenter(None), 100
    channel = SimpleNamespace(send=AsyncMock(side_effect=[RuntimeError("send"), None]))
    guild = SimpleNamespace(get_channel=lambda _: channel)
    repo = SimpleNamespace(
        get_channel=AsyncMock(return_value=1),
        was_delivered=AsyncMock(return_value=False),
        mark_delivered=AsyncMock(),
    )
    publisher = DiscordGamePublisher(SimpleNamespace(get_guild=lambda _: guild), repo, presenter)
    publisher = GameRewardPublisher(publisher, rewards)
    with pytest.raises(RuntimeError):
        await publisher.publish(1, game, batch)
    repo.mark_delivered.assert_not_awaited()
    channel.send.side_effect = None
    await publisher.publish(1, game, batch)
    repo.mark_delivered.assert_awaited()
    assert [e.amount for e in await rewards.history(1, 2)] == [amount]


@pytest.mark.parametrize("game", ["tft", "lol"])
async def test_game_presenter_shows_actual_cap_amount(rewards, game):
    link = GameLink(1, 2, game, "Name", "BR", "p")
    await rewards.award([RewardClaim(1, 2, "seed", "seed", 290, "seed")])
    if game == "tft":
        matches = tuple(
            RankedMatchEvent(
                game, 1, Queue.RANKED_TFT, str(i), (MatchResult(link, 1, 8, (), (), None),)
            )
            for i in range(2)
        )
        batch, presenter = EventBatch((), matches), TftPresenter(None)
    else:
        batch = EventBatch(
            (),
            (),
            lol_events=tuple(LolSpecialEvent(link, str(i), "pentakill", 1) for i in range(2)),
        )
        presenter = LolPresenter(None)
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(get_channel=lambda _: channel)
    repo = SimpleNamespace(
        get_channel=AsyncMock(return_value=1),
        was_delivered=AsyncMock(return_value=False),
        mark_delivered=AsyncMock(),
    )
    publisher = DiscordGamePublisher(SimpleNamespace(get_guild=lambda _: guild), repo, presenter)
    await GameRewardPublisher(publisher, rewards).publish(1, game, batch)
    embeds = [
        item
        for call in channel.send.await_args_list
        for item in (call.kwargs.get("embeds") or [call.kwargs["embed"]])
    ]
    content = "\n".join(
        (e.description or "") + "\n" + "\n".join(f.value for f in e.fields) for e in embeds
    )
    reward = "+10 moedas" if game == "lol" else "+10 🪙"
    assert content.count(reward) == 1


async def test_achievement_presentation_cap_and_zero(rewards):
    player = LinkedPlayer(1, 2, "xbox", "p", "name", rewards.clock.now())
    events = tuple(
        AchievementEvent(
            AchievementKind.ACHIEVEMENT,
            player,
            str(i),
            rewards.clock.now(),
            title_name="Game",
            name="Test",
            rarity_percentage=0.5,
        )
        for i in range(2)
    )
    await rewards.award([RewardClaim(1, 2, "seed", "seed", 280, "seed")])
    from pequeno_principe.domain.rewards import claims_for_achievement_events

    coins = await rewards.award(claims_for_achievement_events(events))
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(get_channel=lambda _: channel, get_member=lambda _: None)
    publisher = DiscordAchievementPublisher(
        SimpleNamespace(get_guild=lambda _: guild),
        SimpleNamespace(get_channel=AsyncMock(return_value=1)),
        SimpleNamespace(unit="G", emoji="x", label="Xbox"),
    )
    await publisher.publish_session(AchievementSession(player, None, "Game", events), coins)
    fields = [
        field
        for call in channel.send.await_args_list
        for e in call.kwargs["embeds"]
        for field in e.fields
    ]
    assert [field.value for field in fields if field.name == "Recompensa"].count(
        "+20 moedas 🪙"
    ) == 1
    assert sum(field.value.count("🪙") for field in fields) == 1
    milestone = AchievementEvent(
        AchievementKind.MILESTONE, player, "m", rewards.clock.now(), value=1000
    )
    await publisher.publish_milestone(milestone, {("xbox", 2, "m"): 0})
    assert "🪙" not in channel.send.await_args.kwargs["embed"].description


async def test_statement_empty_and_long_reasons(rewards):
    interaction = SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2),
        is_expired=lambda: False,
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    cog = SimpleNamespace(rewards=rewards)
    await Economy.statement.callback(cog, interaction)
    assert "ainda não tem" in interaction.followup.send.await_args.kwargs["embed"].description
    await rewards.award([RewardClaim(1, 2, "x", str(i), 1, "*" * 300) for i in range(15)])
    await Economy.statement.callback(cog, interaction)
    description = interaction.followup.send.await_args.kwargs["embed"].description
    assert len(description) <= 4096
    assert len(description.splitlines()) == 15
    assert all(line.count("*") == 104 for line in description.splitlines())
