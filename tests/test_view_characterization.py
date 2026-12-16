from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from pequeno_principe.bot.client import PrinceBot
from pequeno_principe.bot.confirmation import Confirm
from pequeno_principe.bot.features.general import HelpView
from pequeno_principe.bot.features.music import Music, QueueView
from pequeno_principe.bot.features.shop import PurchaseConfirmation
from pequeno_principe.services.shop import RefundFailed


def interaction(user_id=1, guild_id=2):
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id),
        guild_id=guild_id,
        response=SimpleNamespace(
            send_message=AsyncMock(), edit_message=AsyncMock(), is_done=Mock(return_value=False)
        ),
        is_expired=Mock(return_value=False),
    )


@pytest.mark.parametrize("kind", ["help", "queue"])
async def test_pagination_owner_edges_and_timeout(kind):
    pages = [discord.Embed(description=str(i)) for i in range(2)]
    tracks = [SimpleNamespace(title=str(i), radio_seed_title=None) for i in range(11)]
    view = HelpView(pages, 1) if kind == "help" else QueueView(tracks, 1)
    assert view.timeout == 180
    assert [(b.label, b.style, b.disabled) for b in view.children] == [
        ("Anterior", discord.ButtonStyle.secondary, True),
        ("Próxima", discord.ButtonStyle.secondary, False),
    ]
    stranger = interaction(3)
    assert not await view.interaction_check(stranger)
    stranger.response.send_message.assert_awaited_once_with(
        "Esta ajuda pertence a outra pessoa."
        if kind == "help"
        else "Esta fila pertence a outra pessoa.",
        ephemeral=True,
    )
    owner = interaction()
    assert await view.interaction_check(owner)
    await view.next_page.callback(owner)
    assert [b.disabled for b in view.children] == [False, True]
    assert owner.response.edit_message.await_args.kwargs["view"] is view
    await view.previous.callback(owner)
    assert [b.disabled for b in view.children] == [True, False]
    await view.on_timeout()
    assert [b.disabled for b in view.children] == [True, False]
    assert owner.response.edit_message.await_count == 2


async def test_confirmation_ownership_and_timeout_without_message():
    request = SimpleNamespace(user_id=1, guild_id=2)
    for view in (Confirm(1, None), PurchaseConfirmation(None, request)):
        assert view.timeout == (60 if isinstance(view, Confirm) else 120)
        stranger = interaction(3)
        await view.confirm.callback(stranger)
        assert stranger.response.send_message.await_count == 1
        await view.on_timeout()
        assert all(button.disabled for button in view.children)


async def test_purchase_confirmation_checks_guild_only_for_purchase():
    view = PurchaseConfirmation(None, SimpleNamespace(user_id=1, guild_id=2))
    other_guild = interaction(guild_id=3)
    await view.confirm.callback(other_guild)
    assert other_guild.response.send_message.await_count == 1
    await view.cancel.callback(other_guild)
    other_guild.response.edit_message.assert_awaited_once()


async def test_queue_rapid_clicks_stay_within_real_pages():
    tracks = [SimpleNamespace(title=str(i), radio_seed_title=None) for i in range(11)]
    view = QueueView(tracks, 1)
    owner = interaction()
    for _ in range(4):
        await view.next_page.callback(owner)
    assert view.page == 1
    for _ in range(4):
        await view.previous.callback(owner)
    assert view.page == 0


async def test_queue_voice_error_is_handled_once():
    owner = interaction()
    owner.user.voice = None
    cog = object.__new__(Music)
    error = ValueError("Entre em um canal de voz primeiro.")
    await cog.cog_app_command_error(owner, error)
    await PrinceBot.on_tree_error(None, owner, error)
    assert owner.response.send_message.await_count == 1


async def test_failed_refund_warns_user_to_contact_admin():
    request = SimpleNamespace(user_id=1, guild_id=2)
    view = PurchaseConfirmation(SimpleNamespace(buy=AsyncMock(side_effect=RefundFailed())), request)
    owner = interaction()
    owner.response.is_done.return_value = True
    owner.followup = SimpleNamespace(send=AsyncMock())
    await view.confirm.callback(owner)
    description = owner.followup.send.await_args.kwargs["embed"].description
    assert "Não consegui devolver" in description
    assert "administrador" in description
