from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot import card_theme
from pequeno_principe.bot.tft_presenter import TftPresenter, match_card
from pequeno_principe.domain.game_events import (
    EventBatch,
    MatchResult,
    RankedMatchEvent,
    SnapshotDiff,
)
from pequeno_principe.domain.game_stats import GameLink, Queue, Rank, Tier
from pequeno_principe.infra.tft_mappers import map_match
from pequeno_principe.services.game_events import SnapshotEventEngine, TftMatchSummarizer


async def test_two_tft_winners_have_two_cards_in_each_publication():
    links = [GameLink(1, i, "tft", f"Jogador {i}", "BR", str(i)) for i in (1, 2)]
    results = tuple(MatchResult(link, 1, 8, (), (), None) for link in links)
    match = RankedMatchEvent("tft", 1, Queue.RANKED_TFT_DOUBLE_UP, "m", results)
    posts = [post async for post in TftPresenter(None).publications(EventBatch((), (match,)))]
    assert [(p.keys, len(p.cards)) for p in posts] == [(("win:match:m",), 2), (("match:m",), 2)]


@pytest.mark.parametrize(
    "queue_id,queue,label",
    [
        (1100, Queue.RANKED_TFT, "Ranqueada"),
        (1160, Queue.RANKED_TFT_DOUBLE_UP, "Duplas"),
        (1130, Queue.RANKED_TFT_TURBO, "Hiperrenovação"),
    ],
)
async def test_summary_maps_and_presents_each_player(queue_id, queue, label):
    data = {
        "info": {
            "queue_id": queue_id,
            "game_datetime": 1700000000000,
            "game_length": 1801.9,
            "participants": [
                {
                    "puuid": "p1",
                    "placement": 1,
                    "level": 9,
                    "traits": [{"name": "mage", "tier_current": 2, "num_units": 4}],
                },
                {"puuid": "p2", "placement": 8},
            ],
        }
    }
    match = map_match(data, "m")
    links = [GameLink(1, i, "tft", f"Jogador {i}", "BR", f"p{i}") for i in (1, 2)]
    batch = SnapshotEventEngine("tft", [queue], TftMatchSummarizer()).diff(
        tuple(SnapshotDiff(link, {}, {}, (match,)) for link in links)
    )
    names = SimpleNamespace(resolve=AsyncMock(return_value="Feiticeiros"))
    posts = [post async for post in TftPresenter(names).publications(batch)]
    assert [post.channel for post in posts] == ["achievements", "tft"]
    post = posts[-1]
    assert post.keys == ("match:m",) and post.card_users == (1, 2)
    first, last = post.cards
    assert first.title == "1º lugar · TFT" and first.color == card_theme.TOP_FOUR
    assert (
        first.description
        == f"{label} · {'Top 2' if queue == Queue.RANKED_TFT_DOUBLE_UP else 'Top 4'} · 30:01"
    )
    assert ("Principais traços", "4 Feiticeiros", False) in first.fields
    assert first.timestamp == datetime.fromtimestamp(1700000000, UTC)
    assert first.footer == "Pequeno Príncipe • TFT"
    assert last.color == card_theme.NEUTRAL and last.fields == ()
    assert last.author.name == "Jogador 2"


@pytest.mark.parametrize(
    "placement,before,after,read,expected",
    [
        (4, 10, 20, False, 10),
        (8, 20, 10, False, -10),
        (8, 10, 20, False, None),
        (4, 10, 10, False, None),
        (4, 10, 10, True, 0),
    ],
)
def test_points_require_attributable_rank_change(placement, before, after, read, expected):
    queue = Queue.RANKED_TFT
    link = GameLink(1, 1, "tft", "Nome", "BR", "p")
    match = map_match(
        {"info": {"queue_id": 1100, "participants": [{"puuid": "p", "placement": placement}]}}, "m"
    )
    diff = SnapshotDiff(
        link,
        {queue: Rank(Tier.GOLD, "I", before, 4, 3)},
        {queue: Rank(Tier.GOLD, "I", after, 5, 3)},
        (match,),
        {queue: 1},
        read,
    )
    result = (
        SnapshotEventEngine("tft", [queue], TftMatchSummarizer())
        .diff((diff,))
        .matches[0]
        .results[0]
    )
    assert result.points_change == expected


@pytest.mark.parametrize("wins,losses", [(4, 3), (6, 3), (6, 2), (3, 5), (None, None)])
def test_tft_points_require_one_counter_increment(wins, losses):
    queue = Queue.RANKED_TFT
    link = GameLink(1, 1, "tft", "Nome", "BR", "p")
    match = map_match(
        {"info": {"queue_id": 1100, "participants": [{"puuid": "p", "placement": 1}]}}, "m"
    )
    diff = SnapshotDiff(
        link,
        {queue: Rank(Tier.GOLD, "I", 10, 4, 3)},
        {queue: Rank(Tier.GOLD, "I", 10, wins, losses)},
        (match,),
        {queue: 1},
        True,
    )
    assert (
        SnapshotEventEngine("tft", [queue], TftMatchSummarizer())
        .diff((diff,))
        .matches[0]
        .results[0]
        .points_change
        is None
    )


def test_missing_or_invalid_times_are_optional():
    match = map_match({"info": {"game_datetime": "invalid", "game_length": float("nan")}}, "m")
    assert match.ended_at_ms is None and match.duration is None


@pytest.mark.parametrize("placement,team", [(i, (i + 1) // 2) for i in range(1, 9)])
def test_double_up_team_placement_is_presentation_only(placement, team):
    link = GameLink(1, 1, "tft", "Nome", "BR", "p")
    result = MatchResult(link, placement, None, (), (), None)
    match = RankedMatchEvent("tft", 1, Queue.RANKED_TFT_DOUBLE_UP, "m", (result,))
    card = match_card(match, result, [])
    assert card.title == f"{team}º lugar · TFT"
    assert card.color == (card_theme.TOP_FOUR if team <= 2 else card_theme.NEUTRAL)
    assert ("Top 2" in card.description) == (team <= 2)
    assert result.placement == placement


async def test_unavailable_trait_names_do_not_block_winner_or_summary():
    match = map_match(
        {
            "info": {
                "queue_id": 1100,
                "participants": [
                    {
                        "puuid": "p",
                        "placement": 1,
                        "traits": [{"name": "mage", "tier_current": 1, "num_units": 2}],
                    }
                ],
            }
        },
        "m",
    )
    link = GameLink(1, 1, "tft", "Nome", "BR", "p")
    batch = SnapshotEventEngine("tft", [Queue.RANKED_TFT], TftMatchSummarizer()).diff(
        (SnapshotDiff(link, {}, {}, (match,)),)
    )
    posts = [post async for post in TftPresenter(None).publications(batch)]
    assert len(posts) == 2
    assert not posts[-1].cards[0].fields
