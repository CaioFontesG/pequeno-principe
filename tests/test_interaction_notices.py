from unittest.mock import AsyncMock, Mock

import pytest
from discord import app_commands

from pequeno_principe.bot.client import PrinceBot
from pequeno_principe.bot.responses import notice_card, respond_card
from pequeno_principe.domain.cards import validate_cards


def interaction(*, done=False, expired=False):
    return Mock(
        is_expired=Mock(return_value=expired),
        response=Mock(is_done=Mock(return_value=done), send_message=AsyncMock()),
        followup=Mock(send=AsyncMock()),
    )


@pytest.mark.parametrize("done", [False, True])
@pytest.mark.asyncio
async def test_notice_delivery_keeps_visibility_and_mentions_safe(done):
    target = interaction(done=done)
    await respond_card(
        target, notice_card("Tente novamente.", title="Aviso", warning=True), ephemeral=False
    )
    sender = target.followup.send if done else target.response.send_message
    kwargs = sender.await_args.kwargs
    assert kwargs["ephemeral"] is False
    assert kwargs["allowed_mentions"].everyone is False
    assert kwargs["embed"].colour.value == 0xE67E22
    assert kwargs["embed"].footer.text == "Pequeno Príncipe"


@pytest.mark.asyncio
async def test_expired_interaction_is_not_sent():
    target = interaction(expired=True)
    await respond_card(target, notice_card("Erro", title="Erro"))
    target.response.send_message.assert_not_awaited()
    target.followup.send.assert_not_awaited()


@pytest.mark.parametrize(
    ("error", "title", "color"),
    [
        (app_commands.MissingPermissions(["manage_guild"]), "Permissão necessária", 0xE67E22),
        (app_commands.BotMissingPermissions(["manage_guild"]), "Permissão necessária", 0xE67E22),
        (
            app_commands.CommandOnCooldown(app_commands.Cooldown(1, 30), 15),
            "Aguarde um pouco",
            0xE67E22,
        ),
        (RuntimeError("segredo interno"), "Não consegui concluir o comando", 0xE74C3C),
    ],
)
@pytest.mark.asyncio
async def test_tree_errors_are_private_and_do_not_expose_exception(error, title, color):
    target = interaction()
    await PrinceBot.on_tree_error(None, target, error)
    kwargs = target.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert kwargs["embed"].title == title
    assert kwargs["embed"].colour.value == color
    assert "segredo interno" not in kwargs["embed"].description


def test_notice_respects_embed_limits():
    card = notice_card("texto " * 1000, title="Título " * 100)
    validate_cards([card])
