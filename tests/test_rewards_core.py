from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from pequeno_principe.bot.features.economy import Economy
from pequeno_principe.bot.game_publisher import DiscordGamePublisher
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.domain.achievements import AchievementEvent, AchievementKind, LinkedPlayer
from pequeno_principe.domain.game_events import (
    EventBatch,
    LolSpecialEvent,
    MatchResult,
    Promotion,
    RankedMatchEvent,
)
from pequeno_principe.domain.game_stats import Achievement, GameLink, Queue, Rank, Tier
from pequeno_principe.domain.rewards import (
    RewardClaim,
    claims_for_achievement_events,
    claims_for_game_batch,
)
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.rewards import SQLiteRewardRepository
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.achievement_cycle import AchievementCycle
from pequeno_principe.services.game_rewards import GameRewardPublisher
from pequeno_principe.services.rewards import RewardService


def test_achievement_rules():
    now = datetime.now(UTC)
    for platform in ("xbox", "steam"):
        player = LinkedPlayer(1, 2, platform, "p", "name", now)
        events = [
            AchievementEvent(
                AchievementKind.ACHIEVEMENT,
                player,
                str(i),
                now,
                title_name="Jogo",
                rarity_percentage=rarity,
            )
            for i, rarity in enumerate((20.01, 20, 2, 0.5))
        ]
        events += [
            AchievementEvent(kind, player, kind.value, now, title_name="Jogo")
            for kind in (AchievementKind.COMPLETION, AchievementKind.MILESTONE)
        ]
        claims = claims_for_achievement_events(events)
        assert [c.amount for c in claims] == (
            [20, 50, 200, 100] if platform == "xbox" else [20, 50, 200]
        )
        assert all(len(c.reason) <= 100 and c.source == platform for c in claims)


def test_game_rules():
    link = GameLink(1, 2, "lol", "n", "t", "p")
    gold4, gold3, plat4 = (
        Rank(Tier.GOLD, "IV", 0),
        Rank(Tier.GOLD, "III", 0),
        Rank(Tier.PLATINUM, "IV", 0),
    )
    promotions = tuple(
        Promotion(link, Queue.RANKED_SOLO_5x5, a, b, False)
        for a, b in ((gold4, gold3), (gold3, plat4), (plat4, gold4))
    )
    batch = EventBatch(
        promotions,
        (),
        ((link, (Achievement(7, "a", "PLATINUM", "t"),)),),
        lol_events=(LolSpecialEvent(link, "m", "pentakill", 2),),
    )
    claims = claims_for_game_batch(
        "lol", 1, batch, 2026, challenge_level_changes={(2, 7, "PLATINUM")}
    )
    assert [c.amount for c in claims] == [50, 150, 200, 30]
    assert claims[0].key.endswith(":2026")
    assert not any(
        c.key.startswith("challenge:") for c in claims_for_game_batch("lol", 1, batch, 2026)
    )
    tft = GameLink(1, 2, "tft", "n", "t", "p")
    result = MatchResult(tft, 1, 9, (), (), None)
    match = RankedMatchEvent("tft", 1, Queue.RANKED_TFT, "m", (result,))
    batch = EventBatch(
        (
            Promotion(tft, Queue.RANKED_TFT, gold4, gold3, False),
            Promotion(tft, Queue.RANKED_TFT, gold3, plat4, False),
        ),
        (match,),
    )
    assert [c.amount for c in claims_for_game_batch("tft", 1, batch, 2026)] == [50, 150, 30]


@pytest.fixture
async def repository(tmp_path):
    database = Database(tmp_path / "rewards.db")
    await database.open()
    await database.migrate()
    yield SQLiteRewardRepository(database)
    await database.close()


class Clock:
    def __init__(self):
        self.value = datetime(2026, 1, 2, 2, 59, tzinfo=UTC)

    def now(self):
        return self.value


async def test_game_publisher_rewards_without_channel_once(repository):
    service = RewardService(repository, Clock(), ZoneInfo("UTC"))
    channels = SimpleNamespace(get_channel=AsyncMock(return_value=None))
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: None), channels, TftPresenter(None)
    )
    publisher = GameRewardPublisher(publisher, service)
    link = GameLink(1, 2, "tft", "Nome", "BR", "p")
    match = RankedMatchEvent(
        "tft", 1, Queue.RANKED_TFT, "m", (MatchResult(link, 1, 8, (), (), None),)
    )
    batch = EventBatch((), (match,))
    await publisher.publish(1, "tft", batch)
    await publisher.publish(1, "tft", batch)
    assert [entry.amount for entry in await service.history(1, 2)] == [30]


async def test_cycle_retry_awards_once_before_delivery(repository):
    clock = Clock()
    service = RewardService(repository, clock, ZoneInfo("UTC"))
    player = LinkedPlayer(1, 2, "xbox", "p", "name", clock.now())
    event = AchievementEvent(AchievementKind.MILESTONE, player, "m", clock.now(), value=1000)
    repo = SimpleNamespace(
        links=AsyncMock(return_value=[]),
        pending=AsyncMock(return_value=[event]),
        get_link=AsyncMock(return_value=event.player),
        mark_delivered=AsyncMock(),
    )
    from pequeno_principe.ports.messages import Delivery

    publisher = SimpleNamespace(
        publish_milestone=AsyncMock(side_effect=[RuntimeError(), Delivery.NOT_CONFIGURED])
    )
    cycle = AchievementCycle("xbox", None, repo, None, None, publisher, clock, rewards=service)
    await cycle.run()
    repo.mark_delivered.assert_not_awaited()
    await cycle.run()
    repo.mark_delivered.assert_awaited_once_with(event)
    assert [entry.amount for entry in await service.history(1, 2)] == [100]
    assert publisher.publish_milestone.await_args.args[1][("xbox", 2, "m")] == 100


async def test_presenters_show_rewards_on_correct_lines():
    tft = GameLink(1, 2, "tft", "Um", "BR", "p")
    other = GameLink(1, 3, "tft", "Dois", "BR", "q")
    match = RankedMatchEvent(
        "tft",
        1,
        Queue.RANKED_TFT,
        "m",
        tuple(MatchResult(link, 1, 8, (), (), None) for link in (tft, other)),
    )
    posts = [
        post
        async for post in TftPresenter(None).publications(
            EventBatch((), (match,)), {("tft", 2, "win:m"): 30, ("tft", 3, "win:m"): 0}
        )
    ]
    assert ("Recompensa", "+30 moedas", True) in posts[0].cards[0].fields
    assert all(field[0] != "Recompensa" for field in posts[0].cards[1].fields)
    lol = GameLink(1, 2, "lol", "Um", "BR", "p")
    batch = EventBatch(
        (),
        (),
        ((lol, (Achievement(7, "Desafio", "PLATINUM", None),)),),
        lol_events=(LolSpecialEvent(lol, "m", "pentakill", 1),),
    )
    coins = {("lol", 2, "penta:m"): 100, ("lol", 2, "challenge:7:PLATINUM"): 30}
    posts = [post async for post in LolPresenter(None).publications(batch, coins)]
    assert ("Recompensa", "+100 moedas", True) in posts[0].cards[0].fields
    assert ("Recompensa", "+30 moedas", True) in posts[1].cards[0].fields


async def test_statement_is_private_and_uses_local_time(repository):
    service = RewardService(repository, Clock(), ZoneInfo("America/Sao_Paulo"))
    await service.award([RewardClaim(1, 2, "xbox", "x", 50, "Vitória")])
    interaction = SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2),
        is_expired=lambda: False,
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    cog = SimpleNamespace(rewards=service)
    await Economy.statement.callback(cog, interaction)
    interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    description = interaction.followup.send.await_args.kwargs["embed"].description
    assert "+50 🪙" in description and "Vitória" in description


async def test_cap_idempotency_turnover_and_history(repository):
    clock = Clock()
    service = RewardService(repository, clock, ZoneInfo("America/Sao_Paulo"))
    claims = [
        RewardClaim(1, 2, "xbox", str(i), amount, f"motivo {i}")
        for i, amount in enumerate((200, 150, 30))
    ]
    assert list((await service.award(claims)).values()) == [200, 100, 0]
    assert list((await service.award(claims)).values()) == [200, 100, 0]
    clock.value = datetime(2026, 1, 2, 3, 0, tzinfo=UTC)
    assert list((await service.award(claims)).values()) == [200, 100, 0]
    assert await service.award([RewardClaim(1, 2, "steam", "new", 30, "novo")]) == {
        ("steam", 2, "new"): 30
    }
    history = await service.history(1, 2)
    assert [entry.amount for entry in history] == [30, 100, 200]
    assert history[1].reason == "motivo 1"
    assert all(entry.created_at.tzinfo == UTC for entry in history)


async def test_atomic_rollback_and_service_continues(repository, monkeypatch):
    original = SQLiteWalletRepository.apply_balance_change

    async def fail_for_one(db, guild_id, user_id, amount, reason):
        await original(db, guild_id, user_id, amount, reason)
        if user_id == 2:
            raise RuntimeError("failure")

    monkeypatch.setattr(SQLiteWalletRepository, "apply_balance_change", fail_for_one)
    service = RewardService(repository, Clock(), ZoneInfo("UTC"))
    bad = RewardClaim(1, 2, "xbox", "a", 50, "teste")
    good = RewardClaim(1, 3, "xbox", "b", 50, "teste")
    with pytest.raises(ExceptionGroup):
        await service.award([bad, good])
    assert await SQLiteWalletRepository(repository.database).balance(1, 2) == 0
    assert await SQLiteWalletRepository(repository.database).balance(1, 3) == 50
    monkeypatch.setattr(SQLiteWalletRepository, "apply_balance_change", original)
    assert (await service.award([bad, good])) == {("xbox", 2, "a"): 50, ("xbox", 3, "b"): 50}
