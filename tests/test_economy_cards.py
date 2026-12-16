from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.economy_presenter import daily_card, profile_card
from pequeno_principe.bot.features.economy import Economy
from pequeno_principe.domain.cards import validate_cards

NOW = datetime(2026, 12, 16, tzinfo=UTC)


@pytest.mark.parametrize(
    ("xp", "expected"),
    [
        (0, "Nível 0 · `□□□□□□□□□□` 0%"),
        (99, "Nível 0 · `■■■■■■■■■□` 99%"),
        (100, "Nível 1 · `□□□□□□□□□□` 0%"),
        (399, "Nível 1 · `■■■■■■■■■□` 99%"),
        (400, "Nível 2 · `□□□□□□□□□□` 0%"),
    ],
)
def test_profile_level_boundaries(xp, expected):
    card = profile_card("Luna", None, xp, 1240, 4, NOW)
    assert card.description.startswith(expected)
    assert card.author.icon_url is None
    assert card.timestamp == NOW
    validate_cards([card])


def test_daily_repeated_and_maximum():
    repeated = daily_card("Luna", None, False, 8, 0, NOW)
    assert "já resgatada" in repeated.title
    assert "amanhã" in repeated.description
    assert "ganhou" not in repeated.description
    capped = daily_card("Luna", "https://example.com/avatar.png", True, 12, 170, NOW)
    assert "170 moedas" in capped.description
    assert "bônus máximo" in capped.description
    assert "170 moedas" in capped.fields[1][1]
    validate_cards([repeated, capped])


@pytest.mark.asyncio
async def test_daily_command_keeps_ephemeral_and_handles_missing_avatar():
    service = SimpleNamespace(daily=AsyncMock(return_value=(False, 3, 0)))
    cog = SimpleNamespace(service=service)
    interaction = SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2, display_name="Luna"),
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
        is_expired=lambda: False,
    )
    await Economy.daily.callback(cog, interaction)
    interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    kwargs = interaction.followup.send.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert "já resgatada" in kwargs["embed"].title
    assert kwargs["embed"].author.icon_url is None
