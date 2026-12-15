import pytest

from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.game_events import LolSpecialEvent, Promotion
from pequeno_principe.domain.game_stats import Achievement, GameLink, Queue, Rank, Tier
from pequeno_principe.domain.lol_rarity import LolTierPolicy
from pequeno_principe.infra.lol_mappers import challenge_percentage, map_achievements


@pytest.mark.parametrize(
    ("tier", "expected"),
    [
        (Tier.GOLD, Rarity.UNCOMMON),
        (Tier.PLATINUM, Rarity.RARE),
        (Tier.EMERALD, Rarity.RARE),
        (Tier.DIAMOND, Rarity.RARE),
        (Tier.MASTER, Rarity.LEGENDARY),
        (Tier.GRANDMASTER, Rarity.LEGENDARY),
        (Tier.CHALLENGER, Rarity.LEGENDARY),
    ],
)
def test_promotion_rarity(tier, expected):
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    division = None if tier in (Tier.MASTER, Tier.GRANDMASTER, Tier.CHALLENGER) else "IV"
    event = Promotion(
        link, Queue.RANKED_SOLO_5x5, Rank(Tier.IRON, "IV", 0), Rank(tier, division, 0), False
    )
    assert LolTierPolicy().rarity(event) == expected


def test_division_multikills_and_challenges():
    policy = LolTierPolicy()
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    promotion = Promotion(
        link,
        Queue.RANKED_SOLO_5x5,
        Rank(Tier.DIAMOND, "IV", 0),
        Rank(Tier.DIAMOND, "III", 0),
        False,
    )
    assert policy.rarity(promotion) == Rarity.COMMON
    assert policy.rarity(LolSpecialEvent(link, "1", "quadrakill", 1)) == Rarity.COMMON
    assert policy.rarity(LolSpecialEvent(link, "1", "pentakill", 1)) == Rarity.RARE
    for level, expected in [
        ("PLATINUM", Rarity.UNCOMMON),
        ("DIAMOND", Rarity.RARE),
        ("MASTER", Rarity.RARE),
        ("GRANDMASTER", Rarity.LEGENDARY),
        ("CHALLENGER", Rarity.LEGENDARY),
    ]:
        assert policy.rarity(Achievement(1, "x", level, None)) == expected
    for percentage, expected in [
        (0.99, Rarity.LEGENDARY),
        (1, Rarity.RARE),
        (5, Rarity.UNCOMMON),
        (20, Rarity.UNCOMMON),
        (20.1, Rarity.COMMON),
    ]:
        assert policy.rarity(Achievement(1, "x", "MASTER", None, percentage)) == expected


def test_challenge_percentile_conversion():
    assert challenge_percentage(0.05) == 5
    assert challenge_percentage(5, scale="percent") == 5
    assert challenge_percentage(5) is None
    assert challenge_percentage(float("nan")) is None
    assert (
        map_achievements({"challenges": [{"challengeId": 1, "percentile": 0.01}]}, {})[
            0
        ].rarity_percentage
        == 1
    )
