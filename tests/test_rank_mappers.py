import pytest

from pequeno_principe.domain.game_stats import Queue, Rank, RatedRank, RatedTier, Tier
from pequeno_principe.infra.lol_mappers import map_ranks as map_lol_ranks
from pequeno_principe.infra.tft_mappers import map_ranks as map_tft_ranks


@pytest.mark.parametrize(
    ("mapper", "queue"),
    [(map_lol_ranks, "RANKED_SOLO_5x5"), (map_tft_ranks, "RANKED_TFT")],
)
def test_invalid_and_unknown_rank_entries_are_ignored(mapper, queue):
    assert mapper(
        [
            None,
            {},
            {"queueType": "UNKNOWN", "tier": "GOLD"},
            {"queueType": queue, "tier": "UNKNOWN"},
            {"queueType": queue, "tier": "GOLD", "leaguePoints": "invalid"},
            {"queueType": queue, "tier": "MASTER", "rank": "I", "leaguePoints": "12"},
        ]
    ) == {Queue(queue): Rank(Tier.MASTER, None, 12)}


def test_rank_mapper_input_differences_and_tft_queues():
    assert map_lol_ranks(42) == {}
    with pytest.raises(TypeError):
        map_tft_ranks(42)
    assert map_tft_ranks(
        [
            {"queueType": "RANKED_SOLO_5x5", "tier": "GOLD"},
            {"queueType": "RANKED_TFT_TURBO", "ratedTier": "UNKNOWN", "ratedRating": 1},
            {"queueType": "RANKED_TFT_TURBO", "ratedTier": "BLUE", "ratedRating": "2000"},
            {"queueType": "RANKED_TFT_DOUBLE_UP", "tier": "GOLD", "rank": "II"},
        ]
    ) == {
        Queue.RANKED_TFT_TURBO: RatedRank(RatedTier.BLUE, 2000),
        Queue.RANKED_TFT_DOUBLE_UP: Rank(Tier.GOLD, "II", None),
    }


@pytest.mark.parametrize(
    "mapper,queue", [(map_lol_ranks, "RANKED_SOLO_5x5"), (map_tft_ranks, "RANKED_TFT")]
)
def test_missing_points_and_counters(mapper, queue):
    rank = mapper([{"queueType": queue, "tier": "GOLD", "rank": "II", "wins": 12, "losses": 8}])[
        Queue(queue)
    ]
    assert (rank.points, rank.wins, rank.losses) == (None, 12, 8)
