from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.betting_presenter import bet_card
from pequeno_principe.bot.card_theme import DEALS, NEUTRAL, VICTORY
from pequeno_principe.bot.features.betting import Betting, view_for
from pequeno_principe.domain.cards import validate_cards


def market(status="open", stakes=None):
    return SimpleNamespace(
        id=42,
        question="Equipe vence?",
        side_a="Vitória",
        side_b="Derrota",
        status=status,
        stakes=stakes or {},
    )


@pytest.mark.parametrize(
    ("status", "color", "text"),
    [
        ("open", DEALS, "Apostas abertas"),
        ("closed", NEUTRAL, "Apostas encerradas"),
        ("cancelled", NEUTRAL, "devolvidos"),
        ("resolved_0", VICTORY, "Resultado · Vitória"),
        ("resolved_1", NEUTRAL, "reembolsadas"),
    ],
)
def test_states(status, color, text):
    card = bet_card(market(status, {1: (0, 100)}))
    assert card.color == color
    assert text in card.description
    assert card.footer == "Pequeno Príncipe • Apostas"
    assert (
        ("Pago aos vencedores", "100 moedas", True) in card.fields
        if status == "resolved_0"
        else True
    )
    validate_cards([card])


def test_deadline_and_large_market():
    bet = market(stakes={i: (i % 2, 10**15) for i in range(1, 500)})
    bet.side_a = "*" * 80
    card = bet_card(bet, 1797374400)
    assert "<t:1797374400:R>" in card.description
    assert "499000000000000000 moedas" in card.fields[2][1]
    validate_cards([card])


@pytest.mark.asyncio
async def test_refresh_edits_same_message_and_preserves_buttons_and_deadline():
    bet = market()
    service = SimpleNamespace(get_bet=AsyncMock(return_value=bet))
    cog = Betting(None, SimpleNamespace(betting=service))
    message = SimpleNamespace(
        content="Apostas abertas até <t:123:F> (<t:123:R>).", edit=AsyncMock()
    )
    await cog.refresh(SimpleNamespace(guild_id=9), 42, message)
    args = message.edit.await_args.kwargs
    assert "<t:123:R>" in args["embed"].description
    assert [item.custom_id for item in args["view"].children] == [
        item.custom_id for item in view_for(bet).children
    ]
    assert args["allowed_mentions"].to_dict() == {"parse": []}
