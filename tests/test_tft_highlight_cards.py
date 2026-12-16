from types import SimpleNamespace
from unittest.mock import AsyncMock

from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.domain.cards import validate_cards
from pequeno_principe.domain.game_events import (
    EventBatch,
    MatchResult,
    RankedMatchEvent,
    TftThreeStarEvent,
)
from pequeno_principe.domain.game_stats import GameLink, Queue, Trait, Unit


async def test_winner_and_unit_cards_use_actual_reward_and_optional_images():
    link = GameLink(1, 2, "tft", "Luna", "BR", "p")
    unit = Unit("TFT_Ahri", 3)
    winner = MatchResult(link, 1, 9, (Trait("Mage", 1, 6),), (unit,), None, 2)
    match = RankedMatchEvent("tft", 1, Queue.RANKED_TFT, "m", (winner,), ended_at_ms=1700000000000)
    event = TftThreeStarEvent(link, "m", unit, 4)
    names = SimpleNamespace(
        resolve=AsyncMock(
            side_effect=lambda kind, value: {"Mage": "Feiticeiros", "TFT_Ahri": "Ahri"}[value]
        )
    )
    assets = SimpleNamespace(resolve=AsyncMock(return_value="https://example.com/ahri.png"))
    posts = [
        post
        async for post in TftPresenter(names, assets=assets).publications(
            EventBatch((), (match,), tft_events=(event,)), {("tft", 2, "win:m"): 30}
        )
    ]
    first, star = posts[0].cards[0], posts[1].cards[0]
    assert first.title == "1º lugar · TFT"
    assert ("Recompensa", "+30 moedas", True) in first.fields
    assert ("Sequência", "2 primeiros lugares", True) in first.fields
    assert first.image_url == star.image_url == "https://example.com/ahri.png"
    assert star.title == "Ahri chegou a 3 estrelas"
    assert first.timestamp == star.timestamp and first.timestamp is not None
    assert first.footer == star.footer == "Pequeno Príncipe • TFT"
    validate_cards([first, star], nonce=True)


async def test_winner_missing_data_has_no_reward_or_image():
    link = GameLink(1, 2, "tft", "Luna", "BR", "p")
    winner = MatchResult(link, 1, None, (), (), None, 1)
    match = RankedMatchEvent("tft", 1, Queue.RANKED_TFT, "m", (winner,))
    posts = [post async for post in TftPresenter(None).publications(EventBatch((), (match,)))]
    card = posts[0].cards[0]
    assert card.fields == () and card.image_url is None
    assert card.color == 0x3498DB
