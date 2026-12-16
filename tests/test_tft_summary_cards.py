from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot import card_theme
from pequeno_principe.bot.tft_presenter import TftPresenter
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
    assert first.description == f"{label} · Top 4 · 30:01"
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
        {queue: Rank(Tier.GOLD, "I", before)},
        {queue: Rank(Tier.GOLD, "I", after)},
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


def test_missing_or_invalid_times_are_optional():
    match = map_match({"info": {"game_datetime": "invalid", "game_length": float("nan")}}, "m")
    assert match.ended_at_ms is None and match.duration is None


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
