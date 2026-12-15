from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.achievement_cards import AchievementCardPresenter
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    LinkedPlayer,
    Rarity,
)
from pequeno_principe.domain.game_events import (
    LolSpecialEvent,
    MatchResult,
    Promotion,
    SnapshotDiff,
)
from pequeno_principe.domain.game_stats import GameLink, Match, Participant, Queue, Rank, Tier, Unit
from pequeno_principe.domain.tft_rarity import TftTierPolicy
from pequeno_principe.infra.game_names import CommunityDragonNames
from pequeno_principe.services.batch_publisher import BatchPublisher
from pequeno_principe.services.game_events import SnapshotEventEngine, TftMatchSummarizer

LINK = GameLink(1, 2, "tft", "A", "BR", "p")
Q = Queue.RANKED_TFT


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (Tier.GOLD, Tier.GOLD, Rarity.COMMON),
        (Tier.SILVER, Tier.GOLD, Rarity.UNCOMMON),
        (Tier.GOLD, Tier.PLATINUM, Rarity.RARE),
        (Tier.DIAMOND, Tier.MASTER, Rarity.LEGENDARY),
    ],
)
def test_promotion_policy(before, after, expected):
    old = Rank(before, "IV", 0)
    new = Rank(after, None if after == Tier.MASTER else "III", 0)
    assert TftTierPolicy().rarity(Promotion(LINK, Q, old, new, False)) == expected


def test_first_place_policy():
    policy = TftTierPolicy()
    assert policy.rarity(MatchResult(LINK, 4, 8, (), (), None)) == Rarity.COMMON
    assert policy.rarity(MatchResult(LINK, 1, 8, (), (), None, 1)) == Rarity.UNCOMMON
    assert policy.rarity(MatchResult(LINK, 1, 8, (), (), None, 2)) == Rarity.RARE


class FakeCatalog:
    async def cost_for(self, api_name):
        return {"four": 4, "five": 5, "three": 3}.get(api_name.casefold())


@pytest.mark.parametrize("kind", ["fake", "community"])
async def test_catalog_contract(kind, tmp_path):
    if kind == "fake":
        catalog = FakeCatalog()
    else:
        catalog = CommunityDragonNames(tmp_path)
        catalog._write(
            {
                "champions": [
                    {"apiName": "four", "cost": 4},
                    {"apiName": "five", "cost": 5},
                    {"apiName": "three", "cost": 3},
                ]
            }
        )
    assert await catalog.cost_for("FOUR") == 4
    assert await catalog.cost_for("five") == 5
    assert await catalog.cost_for("three") == 3
    assert await catalog.cost_for("unknown") is None


@pytest.mark.parametrize(
    ("unit", "cost"), [("three", None), ("four", 4), ("five", 5), ("unknown", None)]
)
async def test_three_star_cost_boundaries(unit, cost):
    match = Match("m", (Participant("p", 1, 8, units=(Unit(unit, 3),)),), Q)
    diffs = (SnapshotDiff(LINK, {}, {}, (match,)),)
    engine = SnapshotEventEngine("tft", [Q], TftMatchSummarizer(FakeCatalog()))
    events = (await engine.enrich(engine.diff(diffs), diffs)).tft_events
    assert [event.cost for event in events] == ([] if cost is None else [cost])
    if cost:
        assert TftTierPolicy().rarity(events[0]) == (Rarity.RARE if cost == 4 else Rarity.LEGENDARY)


async def test_one_three_star_event_per_match_for_linked_players():
    other = GameLink(1, 3, "tft", "B", "BR", "q")
    match = Match(
        "m",
        (
            Participant("p", 1, 8, units=(Unit("four", 3),)),
            Participant("q", 2, 8, units=(Unit("five", 3),)),
        ),
        Q,
    )
    snapshots = (SnapshotDiff(LINK, {}, {}, (match,)), SnapshotDiff(other, {}, {}, (match,)))
    engine = SnapshotEventEngine("tft", [Q], TftMatchSummarizer(FakeCatalog()))
    events = (await engine.enrich(engine.diff(snapshots), snapshots)).tft_events
    assert {(event.link.user_id, event.cost) for event in events} == {(2, 4), (3, 5)}


async def test_first_streak_follows_chronology_and_resets():
    matches = tuple(
        Match(name, (Participant("p", placement, 8),), Q)
        for name, placement in (("newest", 1), ("loss", 2), ("oldest", 1))
    )
    diffs = (SnapshotDiff(LINK, {}, {}, matches),)
    engine = SnapshotEventEngine("tft", [Q], TftMatchSummarizer())
    batch = await engine.enrich(engine.diff(diffs), diffs)
    assert {match.match_id: match.results[0].first_streak for match in batch.matches} == {
        "oldest": 1,
        "loss": 0,
        "newest": 1,
    }
    assert batch.snapshot_updates[0][1].first_streak == 1


async def test_mixed_lol_tft_steam_batch():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    player = LinkedPlayer(1, 2, "steam", "p", "Jogador", now)
    achievement = AchievementEvent(AchievementKind.ACHIEVEMENT, player, "a", now)
    steam = AchievementCardPresenter(
        SimpleNamespace(emoji="🎮", label="Steam", unit=""), "Jogador", "Jogo", {}
    ).card(achievement)
    lol_event = LolSpecialEvent(LINK, "m", "quadrakill", 1)
    lol = LolPresenter(None).card(lol_event, 2, "LoL", "Quadra")
    tft = TftPresenter(None).card(MatchResult(LINK, 1, 8, (), (), None, 1), "TFT", "Vitória")
    from pequeno_principe.ports.messages import SendResult, SendStatus

    sink = SimpleNamespace(send=AsyncMock(return_value=SendResult(SendStatus.SENT, 1)))
    presenter = SimpleNamespace(card=lambda item: item, header=lambda batch, index: "Destaques")
    delivered = AsyncMock()
    await BatchPublisher(sink).publish(1, "achievements", [lol, tft, steam], presenter, delivered)
    assert sink.send.await_count == 1
    assert sink.send.await_args.args[3] == [lol, tft, steam]
    delivered.assert_awaited_once()
