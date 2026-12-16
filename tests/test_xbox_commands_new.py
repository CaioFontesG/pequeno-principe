from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.features.xbox import Xbox
from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.achievements import GameProgress, PlayerProfile
from pequeno_principe.ports.achievements import AmbiguousPlayer, PrivacyRestricted
from pequeno_principe.ports.game_stats import GameNotFound


def interaction():
    return SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2),
        response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
        is_expired=lambda: False,
    )


@pytest.fixture
def setup_cog(monkeypatch):
    messages = []

    async def respond(_, message, **kwargs):
        messages.append(message)

    async def respond_card(_, card, **kwargs):
        messages.append(card.description)
        assert card.footer == "Pequeno Príncipe"

    monkeypatch.setattr("pequeno_principe.bot.features.xbox.respond", respond)
    monkeypatch.setattr("pequeno_principe.bot.features.xbox.respond_card", respond_card)
    container = SimpleNamespace(
        xbox_source=object(),
        xbox_links=SimpleNamespace(link=AsyncMock(), get_link=AsyncMock()),
        xbox_queries=SimpleNamespace(
            ranking=AsyncMock(), online=AsyncMock(), profile=AsyncMock(), recent_games=AsyncMock()
        ),
    )
    return Xbox(container), messages


async def test_link_disabled_and_not_found(setup_cog):
    cog, messages = setup_cog
    cog.container.xbox_source = None
    await cog.link(interaction(), "tag")
    assert "não configurada" in messages[-1]
    cog.container.xbox_source = object()
    cog.container.xbox_links.link.side_effect = GameNotFound()
    await cog.link(interaction(), "tag")
    assert "Não encontrei" in messages[-1]
    cog.container.xbox_links.link.side_effect = AmbiguousPlayer()
    await cog.link(interaction(), "tag")
    assert (
        messages[-1] == "Há mais de uma conta com esse nome. Informe também o sufixo (Nome#1234)."
    )


@pytest.mark.parametrize("blocked,pending", [(True, True), (False, True), (False, False)])
async def test_link_success(setup_cog, blocked, pending):
    cog, messages = setup_cog
    cog.container.xbox_links.link.return_value = SimpleNamespace(
        privacy_blocked=blocked, baseline_pending=pending
    )
    ctx = interaction()
    await cog.link(ctx, "tag")
    ctx.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    assert "Todos" in messages[-1] and "antes do vínculo" in messages[-1]
    if blocked:
        assert "bloqueando" in messages[-1]
    elif pending:
        assert "pendente" in messages[-1]


async def test_ranking_and_online(setup_cog):
    cog, messages = setup_cog
    cog.container.xbox_queries.ranking.return_value = [(2, "Jogador", 123)]
    await cog.ranking.callback(cog, interaction())
    assert "123 G" in messages[-1]
    cog.container.xbox_queries.online.return_value = [(SimpleNamespace(name="Jogador"), "Jogo")]
    await cog.online.callback(cog, interaction())
    assert "Jogador" in messages[-1] and "Jogo" in messages[-1]


async def test_profile_recent_games_sorted_and_bounded(setup_cog):
    cog, messages = setup_cog
    cog.container.xbox_links.get_link.return_value = SimpleNamespace(
        player_id="123", name="Astro#1234"
    )
    cog.container.xbox_queries.profile.return_value = PlayerProfile("123", "Jogador", 1000)
    now = datetime.now(UTC)
    games = [
        GameProgress(str(i), f"Jogo *{i}*", i, 5, i * 10, 50, now - timedelta(days=i))
        for i in range(6)
    ]
    games.insert(0, GameProgress("none", "Sem data", 0, None, None, None, None))
    cog.container.xbox_queries.recent_games.return_value = list(reversed(games))
    await cog.profile.callback(cog, interaction())
    result = messages[-1]
    assert "Astro#1234" in result and "Jogador" not in result
    assert "Gamerscore: 1,000 G" in result
    assert result.index(r"Jogo \*0\*") < result.index(r"Jogo \*4\*")
    assert r"Jogo \*5\*" not in result and "Sem data" not in result
    assert "4/5 conquistas · 40/50 G" in result
    cog.container.xbox_queries.recent_games.assert_awaited_once_with("123")
    cog.container.xbox_queries.recent_games.return_value = [games[-1]]
    await cog.profile.callback(cog, interaction())
    assert "🏆" in messages[-1]
    assert len(messages[-1]) <= 4096


@pytest.mark.parametrize("history", [[], PrivacyRestricted()])
async def test_profile_private_history(setup_cog, history):
    cog, messages = setup_cog
    cog.container.xbox_links.get_link.return_value = SimpleNamespace(
        player_id="123", name="Astro#1234"
    )
    cog.container.xbox_queries.profile.return_value = PlayerProfile("123", "Jogador", 1)
    if isinstance(history, Exception):
        cog.container.xbox_queries.recent_games.side_effect = history
    else:
        cog.container.xbox_queries.recent_games.return_value = history
    await cog.profile.callback(cog, interaction())
    assert "histórico" in messages[-1] and "privado" in messages[-1] and "Todos" in messages[-1]


async def test_real_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "test")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))
    bot = Container(Settings.from_env(load_file=False)).create_bot()
    try:
        await bot.setup_hook()
        names = {command.qualified_name for command in bot.tree.walk_commands()}
        assert {
            "vincular riot",
            "vincular xbox",
            "desvincular riot",
            "desvincular xbox",
            "xbox perfil",
            "xbox ranking",
            "xbox online",
        } <= names
    finally:
        await bot.close()
