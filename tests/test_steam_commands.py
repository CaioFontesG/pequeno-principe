from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
from discord.ext import commands

from pequeno_principe.bot.features import steam
from pequeno_principe.bot.features.config import Config
from pequeno_principe.bot.features.steam import Steam, link, unlink
from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.achievements import GameProgress, PlayerProfile
from pequeno_principe.ports.achievements import PrivacyRestricted
from pequeno_principe.ports.game_stats import GameNotFound, GameUnavailable


def interaction():
    response = SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock(), is_done=lambda: True)
    return SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2),
        response=response,
        followup=SimpleNamespace(send=AsyncMock()),
        original_response=AsyncMock(),
        is_expired=lambda: False,
    )


def message(ctx):
    return ctx.followup.send.await_args.kwargs["embed"].description


async def test_link_and_errors():
    ctx = interaction()
    links = SimpleNamespace(
        link=AsyncMock(return_value=SimpleNamespace(privacy_blocked=True, baseline_pending=True))
    )
    container = SimpleNamespace(steam_links=links)
    await link(container, ctx, "/id/exemplo")
    links.link.assert_awaited_once_with(1, 2, "/id/exemplo")
    assert "Detalhes de jogos" in message(ctx)
    links.link.return_value = SimpleNamespace(privacy_blocked=False, baseline_pending=True)
    await link(container, ctx, "exemplo")
    assert "referência inicial será feita depois" in message(ctx)
    for error, expected in [(GameNotFound(), "Não encontrei"), (GameUnavailable(), "Não consegui")]:
        links.link.side_effect = error
        await link(container, ctx, "exemplo")
        assert expected in message(ctx)


async def test_profile_ranking_privacy_and_disabled():
    ctx = interaction()
    links = SimpleNamespace(get_link=AsyncMock(return_value=SimpleNamespace(player_id="123")))
    queries = SimpleNamespace(
        profile=AsyncMock(return_value=PlayerProfile("123", "*nome*", None)),
        recent_games=AsyncMock(return_value=[GameProgress("1", "jogo", 2, 2, None, None, None)]),
        ranking=AsyncMock(return_value=[(1, "baixo", 1), (2, "alto", 9)]),
    )
    cog = Steam(SimpleNamespace(steam_links=links, steam_queries=queries))
    await cog.profile.callback(cog, ctx)
    assert "oculto" in message(ctx) and "2/2 · 100%" in message(ctx)
    assert r"\*nome\*" in message(ctx)
    await cog.ranking.callback(cog, ctx)
    assert message(ctx).index("alto") < message(ctx).index("baixo")
    queries.profile.side_effect = PrivacyRestricted()
    await cog.profile.callback(cog, ctx)
    assert "Detalhes de jogos" in message(ctx)
    cog.container.steam_queries = None
    await cog.ranking.callback(cog, ctx)
    assert message(ctx) == "Integração com a Steam não configurada."


async def test_unlink_confirmation_and_shared_groups():
    ctx = interaction()
    links = SimpleNamespace(unlink=AsyncMock(return_value=True))
    await unlink(SimpleNamespace(steam_links=links), ctx)
    view = ctx.response.send_message.await_args.kwargs["view"]
    assert view is not None
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
    await steam.setup(bot, SimpleNamespace())
    assert "steam" in {command.name for command in bot.tree.get_command("vincular").commands}
    assert "steam" in {command.name for command in bot.tree.get_command("desvincular").commands}
    await bot.close()


def test_steam_channel_specs(tmp_path):
    settings = Settings(
        discord_token="token",
        database_path=tmp_path / "db.sqlite",
        timezone="UTC",
        log_level="INFO",
        ytdlp_cookies=None,
        steam_api_key="key",
    )
    container = Container(settings)
    assert container.game_channel_specs == (
        ("achievements", "conquistas", "🏆・conquistas"),
        ("deals", "promocoes", "🏷️・promocoes"),
    )
    assert "steam" not in {parameter.name for parameter in Config.games.parameters}
    assert container.steam_links is not None and container.steam_queries is not None
