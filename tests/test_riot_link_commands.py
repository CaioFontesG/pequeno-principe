from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from pequeno_principe.bot.features.lol import LoL
from pequeno_principe.bot.features.tft import TFT
from pequeno_principe.ports.game_stats import GameNotFound, GameSourceError


@pytest.mark.parametrize("game", ["lol", "tft"])
@pytest.mark.parametrize(
    ("riot_id", "error", "message"),
    [
        ("invalid", None, "Informe seu Riot ID no formato Nick#TAG."),
        (" Nick # TAG ", GameNotFound, "Não encontrei esse Riot ID. Confira nome, tag e região."),
        (" Nick # TAG ", GameSourceError, "Não consegui consultar a Riot agora. Tente novamente."),
        (" Nick # TAG ", None, None),
    ],
)
async def test_riot_link_flow(game, riot_id, error, message, monkeypatch):
    response = AsyncMock()
    monkeypatch.setattr("pequeno_principe.bot.game_commands.respond", response)
    monkeypatch.setattr(f"pequeno_principe.bot.features.{game}.respond", response)
    link = AsyncMock(side_effect=error)
    profile = SimpleNamespace(invalidate=Mock())
    queries = SimpleNamespace(invalidate=Mock())
    container = SimpleNamespace(
        lol_source=object(),
        tft_source=object(),
        lol_links=SimpleNamespace(link=link),
        tft_links=SimpleNamespace(link=link),
        lol_profile=profile,
        lol_queries=queries,
    )
    interaction = SimpleNamespace(
        guild_id=1, user=SimpleNamespace(id=2), response=SimpleNamespace(defer=AsyncMock())
    )
    if game == "lol":
        await LoL(container).link_lol(interaction, riot_id, "na1", True)
    else:
        await TFT(container).link(interaction, riot_id, "na1")

    if riot_id == "invalid":
        interaction.response.defer.assert_not_awaited()
        link.assert_not_awaited()
    else:
        interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
        args = (1, 2, "Nick", "TAG", "na1")
        link.assert_awaited_once_with(*args, *((True,) if game == "lol" else ()))
    if message is None:
        message = (
            "Conta de LoL vinculada! Suas partidas poderão ser compartilhadas neste servidor. "
            "Use /desvincular lol para sair."
            if game == "lol"
            else "Conta vinculada! A participação é voluntária: suas ranqueadas serão postadas "
            "nos canais de jogos. Use /desvincular tft para sair."
        )
    response.assert_awaited_once_with(interaction, message)
    if game == "lol" and riot_id != "invalid" and error is None:
        profile.invalidate.assert_called_once_with(1, 2)
        queries.invalidate.assert_called_once_with(1, 2)
    else:
        profile.invalidate.assert_not_called()
        queries.invalidate.assert_not_called()
