from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot import card_theme
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.bot.promotion_cards import promotion_card
from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.cards import validate_cards
from pequeno_principe.domain.game_events import EventBatch, Promotion, promotion_delivery_key
from pequeno_principe.domain.game_stats import GameLink, Queue, Rank, RatedRank, RatedTier, Tier
from pequeno_principe.infra.rank_emblems import ConfiguredRankEmblems


@pytest.mark.parametrize("tier", list(Tier))
async def test_default_emblem_is_used_for_each_lol_tier(tmp_path, tier):
    container = Container(Settings("token", tmp_path / "db", "UTC", "INFO", None))
    emblems = container.rank_emblems
    expected = (
        "https://raw.communitydragon.org/latest/plugins/rcp-fe-lol-static-assets/"
        f"global/default/images/ranked-emblem/emblem-{tier.value.lower()}.png"
    )
    link = GameLink(1, 2, "lol", "Jogador", "BR", "p")
    division = None if tier in (Tier.MASTER, Tier.GRANDMASTER, Tier.CHALLENGER) else "IV"
    event = Promotion(
        link, Queue.RANKED_SOLO_5x5, Rank(Tier.SILVER, "I", 90), Rank(tier, division, 0), True
    )
    posts = [
        post
        async for post in LolPresenter(None, rank_emblems=emblems).publications(
            EventBatch((event,), ())
        )
    ]
    assert posts[0].cards[0].image_url == expected
    assert emblems.resolve("tft", tier.value) is None
    assert emblems.resolve("lol", "UNKNOWN") is None


@pytest.mark.parametrize(
    "game,queue,presenter",
    [
        ("lol", Queue.RANKED_SOLO_5x5, LolPresenter),
        ("tft", Queue.RANKED_TFT, TftPresenter),
    ],
)
@pytest.mark.parametrize("amount", [0, 50, 150])
async def test_promotion_presents_real_reward_and_rank(game, queue, presenter, amount):
    link = GameLink(1, 2, game, "Jogador", "BR", "p")
    event = Promotion(link, queue, Rank(Tier.GOLD, "II", 90), Rank(Tier.GOLD, "I", 12), False)
    key = promotion_delivery_key(event)
    coins = {(game, 2, key + ":2026"): amount}
    emblems = ConfiguredRankEmblems({(game, "GOLD"): "https://example.test/gold.png"})
    posts = [
        post
        async for post in presenter(None, rank_emblems=emblems).publications(
            EventBatch((event,), ()), coins
        )
    ]
    card = posts[0].cards[0]
    fields = {name: value for name, value, _ in card.fields}
    assert fields["Elo anterior"] == "Ouro II" and fields["Novo elo"] == "Ouro I"
    assert fields.get("Recompensa") == (f"+{amount} moedas" if amount else None)
    assert "PdL" not in fields and card.timestamp is None
    assert card.color == card_theme.RANK_COLORS["GOLD"]
    assert card.image_url == "https://example.test/gold.png"
    assert card.footer == f"Pequeno Príncipe • {'LoL' if game == 'lol' else 'TFT'}"
    assert card.author.name == "Jogador" and posts[0].author_users == (2,)
    assert posts[0].keys == (key,)
    validate_cards([card], nonce=True)


async def test_emblem_failure_and_rated_rank_fallback():
    link = GameLink(1, 2, "tft", "Nome", "BR", "p")
    event = Promotion(
        link,
        Queue.RANKED_TFT_TURBO,
        RatedRank(RatedTier.GREEN, 1000),
        RatedRank(RatedTier.BLUE, 2000),
        False,
    )

    def fail(*_):
        raise RuntimeError("indisponível")

    presenter = TftPresenter(
        SimpleNamespace(resolve=AsyncMock()), rank_emblems=SimpleNamespace(resolve=fail)
    )
    posts = [post async for post in presenter.publications(EventBatch((event,), ()))]
    card = posts[0].cards[0]
    assert card.image_url is None and card.color == card_theme.RANK_COLORS["BLUE"]
    assert [value for _, value, _ in card.fields] == ["Verde", "Azul"]
    assert ConfiguredRankEmblems().resolve("tft", "BLUE") is None


def test_promotion_keeps_rarity_color_for_unknown_rank_color(monkeypatch):
    from pequeno_principe.domain.tft_rarity import TftTierPolicy

    link = GameLink(1, 2, "tft", "Nome", "BR", "p")
    event = Promotion(
        link,
        Queue.RANKED_TFT_TURBO,
        RatedRank(RatedTier.GREEN, 1000),
        RatedRank(RatedTier.BLUE, 2000),
        False,
    )
    monkeypatch.delitem(card_theme.RANK_COLORS, "BLUE")
    from pequeno_principe.bot.game_cards import game_card

    base = game_card(TftTierPolicy(), event, 2, "Promoção a Azul", "Hiperrenovação")
    assert promotion_card(TftTierPolicy(), event, "tft", 0, None).color == base.color
