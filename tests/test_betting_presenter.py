from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.auto_betting_publisher import DiscordAutoBetPublisher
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
        content="Apostas abertas até <t:123:F> (<t:123:R>).", embeds=[], edit=AsyncMock()
    )
    await cog.refresh(SimpleNamespace(guild_id=9), 42, message)
    args = message.edit.await_args.kwargs
    assert args["content"] is None
    assert "<t:123:R>" in args["embed"].description
    assert [item.custom_id for item in args["view"].children] == [
        item.custom_id for item in view_for(bet).children
    ]
    assert args["allowed_mentions"].to_dict() == {"parse": []}


def test_truncated_participants_indicate_remaining_on_both_sides():
    bet = market(stakes={10**18 + i: (i % 2, 10**18) for i in range(100)})
    card = bet_card(bet)
    lines = card.fields[3][1].splitlines()
    assert len(lines) == 2
    for line in lines:
        shown = line.count("<@")
        assert f"… e mais {50 - shown}" in line
    assert card.fields[2][1] == f"{100 * 10**18} moedas"
    validate_cards([card])


async def test_refresh_keeps_deadline_from_card_after_content_removed():
    bet = market()
    service = SimpleNamespace(get_bet=AsyncMock(return_value=bet))
    cog = Betting(None, SimpleNamespace(betting=service))
    message = SimpleNamespace(
        content="", embeds=[SimpleNamespace(description="<t:123:R>")], edit=AsyncMock()
    )
    await cog.refresh(SimpleNamespace(guild_id=9), 42, message)
    assert "<t:123:R>" in message.edit.await_args.kwargs["embed"].description


async def test_equal_sides_are_rejected_privately_before_defer():
    service = SimpleNamespace(create=AsyncMock())
    cog = Betting(None, SimpleNamespace(betting=service))
    response = SimpleNamespace(is_done=lambda: False, send_message=AsyncMock(), defer=AsyncMock())
    interaction = SimpleNamespace(response=response, is_expired=lambda: False)
    await Betting.create.callback(cog, interaction, "Pergunta", " Vitória ", "vitória")
    assert response.send_message.await_args.kwargs["ephemeral"] is True
    response.defer.assert_not_awaited()
    service.create.assert_not_awaited()


async def test_automatic_publisher_only_puts_deadline_in_card():
    bet = market()
    bet.channel_id, bet.message_id = 3, 4
    message = SimpleNamespace(id=4, content="prazo antigo", edit=AsyncMock())
    channel = SimpleNamespace(
        send=AsyncMock(return_value=message), fetch_message=AsyncMock(return_value=message)
    )
    bot = SimpleNamespace(get_channel=lambda _: channel)
    service = SimpleNamespace(get_bet=AsyncMock(return_value=bet), set_bet_message=AsyncMock())
    publisher = DiscordAutoBetPublisher(bot, service)
    auto_market = SimpleNamespace(guild_id=1, bet_id=42, closes_at=123)
    await publisher.publish(3, auto_market)
    assert not channel.send.await_args.kwargs.get("content")
    assert "<t:123:R>" in channel.send.await_args.kwargs["embed"].description
    await publisher.refresh(auto_market)
    assert message.edit.await_args.kwargs["content"] is None
    assert "<t:123:R>" in message.edit.await_args.kwargs["embed"].description
