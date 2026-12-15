from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.features.config import Config
from pequeno_principe.domain.channel_names import (
    choose_announcements_channel,
    normalize_channel_name,
)
from pequeno_principe.domain.guild_settings import ChannelKind


def channel(channel_id, name, **permissions):
    defaults = dict(view_channel=True, send_messages=True, embed_links=True)
    defaults.update(permissions)
    return SimpleNamespace(
        id=channel_id, name=name, permissions_for=lambda _: SimpleNamespace(**defaults)
    )


def setup(channels, saved=None, legacy=None):
    guild = SimpleNamespace(
        id=1,
        me=object(),
        text_channels=channels,
        get_channel=lambda ident: next((c for c in channels if c.id == ident), None),
        create_text_channel=AsyncMock(),
        create_category=AsyncMock(),
    )
    interaction = SimpleNamespace(
        guild=guild,
        guild_id=1,
        is_expired=lambda: False,
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    game = SimpleNamespace(get_channel=AsyncMock(return_value=saved), set_channel=AsyncMock())
    settings = SimpleNamespace(
        get=AsyncMock(return_value=SimpleNamespace(announcements_channel_id=legacy)),
        set_channel=AsyncMock(),
    )
    return (
        Config(SimpleNamespace(game_channels=game, guild_settings=settings)),
        interaction,
        game,
        settings,
    )


def test_normalization_and_candidate_selection():
    assert normalize_channel_name("📢・AnÚNCIOS") == "anuncios"
    choices = [channel(3, "mais-anuncios"), channel(2, "📢・AnÚNCIOS"), channel(1, "anuncios")]
    assert choose_announcements_channel(choices).id == 1
    assert choose_announcements_channel([]) is None


@pytest.mark.asyncio
async def test_automatic_selection_and_missing_permissions():
    candidate = channel(5, "📢・anúncios", send_messages=False, embed_links=False)
    cog, interaction, game, settings = setup([candidate])
    await cog.announcements.callback(cog, interaction)
    game.set_channel.assert_awaited_once_with(1, "announcements", 5)
    settings.set_channel.assert_awaited_once_with(1, ChannelKind.ANNOUNCEMENTS, 5)
    message = interaction.followup.send.await_args.kwargs["embed"].description
    assert "enviar mensagens" in message and "incorporar links" in message
    assert "ver canal" not in message
    interaction.guild.create_text_channel.assert_not_awaited()
    interaction.guild.create_category.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_candidate_and_saved_channel():
    cog, interaction, game, _ = setup([channel(2, "geral")])
    await cog.announcements.callback(cog, interaction)
    assert "Não encontrei" in interaction.followup.send.await_args.kwargs["embed"].description
    game.set_channel.assert_not_awaited()
    interaction.guild.create_text_channel.assert_not_awaited()


@pytest.mark.asyncio
async def test_existing_and_explicit_channel():
    first, second = channel(1, "geral"), channel(2, "anuncios")
    cog, interaction, game, _ = setup([first, second], legacy=1)
    await cog.announcements.callback(cog, interaction)
    game.set_channel.assert_awaited_with(1, "announcements", 1)
    await cog.announcements.callback(cog, interaction, anuncios=second)
    game.set_channel.assert_awaited_with(1, "announcements", 2)
