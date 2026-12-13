from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.features.riot import Riot
from pequeno_principe.services.riot_link import LinkStatus, RiotLinkResult


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([LinkStatus.LINKED, LinkStatus.UPDATED], ["Conta vinculada", "Vínculo atualizado"]),
        ([LinkStatus.LINKED, LinkStatus.NOT_FOUND], ["Conta vinculada", "Não encontrei"]),
        ([LinkStatus.UNAVAILABLE, LinkStatus.NOT_CONFIGURED], ["Não consegui", "não configurada"]),
        ([LinkStatus.NOT_CONFIGURED, LinkStatus.NOT_CONFIGURED], ["não configurada"]),
    ],
)
async def test_link(statuses, expected, monkeypatch):
    service = SimpleNamespace(
        link=AsyncMock(
            return_value=[
                RiotLinkResult(game, status)
                for game, status in zip(("tft", "lol"), statuses, strict=True)
            ]
        )
    )
    interaction = SimpleNamespace(
        guild_id=1, user=SimpleNamespace(id=2), response=SimpleNamespace(defer=AsyncMock())
    )
    respond = AsyncMock()
    monkeypatch.setattr("pequeno_principe.bot.features.riot.respond", respond)
    await Riot(SimpleNamespace(riot_links=service)).link(interaction, " *Nick* # TAG ", "na1", True)
    interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    service.link.assert_awaited_once_with(1, 2, "*Nick*", "TAG", "na1", True)
    message = respond.await_args.args[1]
    assert all(value in message for value in expected)
    assert "\\*Nick\\*#TAG" in message and "/desvincular riot" in message
    respond.assert_awaited_once()


async def test_invalid_id(monkeypatch):
    respond = AsyncMock()
    monkeypatch.setattr("pequeno_principe.bot.features.riot.respond", respond)
    service = SimpleNamespace(link=AsyncMock())
    interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()))
    await Riot(SimpleNamespace(riot_links=service)).link(interaction, "invalid")
    service.link.assert_not_awaited()
    assert "Nick#TAG" in respond.await_args.args[1]


@pytest.mark.parametrize("removed", [True, False])
async def test_unlink_confirmation(removed, monkeypatch):
    confirm = AsyncMock()
    respond = AsyncMock()
    monkeypatch.setattr("pequeno_principe.bot.features.riot.confirm_unlink", confirm)
    monkeypatch.setattr("pequeno_principe.bot.features.riot.respond", respond)
    service = SimpleNamespace(unlink=AsyncMock(return_value={"tft": removed, "lol": False}))
    interaction = SimpleNamespace(guild_id=1, user=SimpleNamespace(id=2))
    await Riot(SimpleNamespace(riot_links=service)).unlink(interaction)
    service.unlink.assert_not_awaited()
    await confirm.await_args.args[1](interaction)
    service.unlink.assert_awaited_once_with(1, 2)
    assert ("desvinculadas" if removed else "não tem") in respond.await_args.args[1]
