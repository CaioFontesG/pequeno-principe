import pytest

from pequeno_principe.bot.achievement_cards import STYLES
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.game_events import EventBatch, LolSpecialEvent, Promotion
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
    assert challenge_percentage(5) is None
    assert challenge_percentage(float("nan")) is None
    assert challenge_percentage(True) is None
    assert challenge_percentage(1.0) == 100
    assert (
        map_achievements({"challenges": [{"challengeId": 1, "percentile": 0.01}]}, {})[
            0
        ].rarity_percentage
        == 1
    )


@pytest.mark.parametrize(
    ("percentile", "expected"),
    [
        (0.0, Rarity.LEGENDARY),
        (0.04, Rarity.RARE),
        (0.2, Rarity.UNCOMMON),
        (0.3, Rarity.COMMON),
        (1.0, Rarity.COMMON),
        (1.5, Rarity.RARE),
        (-0.1, Rarity.RARE),
        (None, Rarity.RARE),
    ],
)
async def test_challenge_percentile_from_mapper_to_card(percentile, expected):
    achievement = map_achievements(
        {"challenges": [{"challengeId": 1, "level": "MASTER", "percentile": percentile}]}, {}
    )[0]
    policy = LolTierPolicy()
    assert policy.rarity(achievement) == expected
    link = GameLink(1, 2, "lol", "Nome", "BR", "p")
    batch = EventBatch((), (), achievements=((link, (achievement,)),))
    publications = [
        publication async for publication in LolPresenter(None, policy).publications(batch)
    ]
    card = publications[0].cards[0]
    assert card.color == STYLES[expected].color
    assert card.standalone == STYLES[expected].standalone
    assert card.mention_user_ids == ((2,) if expected == Rarity.LEGENDARY else ())
