import asyncio
import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from pequeno_principe.bot.achievement_publisher import DiscordAchievementPublisher
from pequeno_principe.bot.xbox_presenter import XboxPresenter
from pequeno_principe.config import ConfigError, Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    AchievementSession,
    LinkedPlayer,
)
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.domain.play_together import PlayInvite
from pequeno_principe.ports.game_stats import GameRateLimited, GameUnavailable
from pequeno_principe.ports.messages import Delivery
from pequeno_principe.services.achievement_logging import AchievementWarnings
from pequeno_principe.services.achievement_poller import AchievementPoller


def test_config_and_container(monkeypatch, tmp_path):
    monkeypatch.setenv("DISCORD_TOKEN", "token")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "db"))
    monkeypatch.delenv("OPENXBL_API_KEY", raising=False)
    monkeypatch.delenv("XBOX_DATA_SOURCE", raising=False)
    monkeypatch.delenv("RIOT_API_KEY", raising=False)
    monkeypatch.delenv("RIOT_TFT_API_KEY", raising=False)
    monkeypatch.delenv("RIOT_LOL_API_KEY", raising=False)
    disabled = Container(Settings.from_env(load_file=False))
    assert disabled.xbox_source is disabled.xbox_links is disabled.xbox_queries is None
    assert disabled.game_channel_specs == ()
    monkeypatch.setenv("OPENXBL_API_KEY", "secret")
    settings = Settings.from_env(load_file=False)
    assert "secret" not in repr(settings)
    enabled = Container(settings)
    assert enabled.xbox_source and enabled.xbox_links and enabled.xbox_queries
    assert ("xbox", "xbox", "🎮・xbox") in enabled.game_channel_specs
    assert enabled.game_channel_specs[0][0] == "achievements"
    enabled.create_bot()
    assert enabled.xbox_poller in enabled.pollers
    monkeypatch.setenv("XBOX_DATA_SOURCE", "unknown")
    with pytest.raises(ConfigError, match="XBOX_DATA_SOURCE"):
        Settings.from_env(load_file=False)


@pytest.fixture
def publisher():
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(
        id=1,
        get_channel=lambda _: channel,
        get_member=lambda _: SimpleNamespace(display_name="Jogador"),
    )
    bot = SimpleNamespace(
        guilds=[guild], get_guild=lambda guild_id: guild if guild_id == 1 else None
    )
    channels = SimpleNamespace(get_channel=AsyncMock(return_value=42))
    publisher = DiscordAchievementPublisher(bot, channels, XboxPresenter())
    publisher.batches.sink.sleep = AsyncMock()
    return publisher, channel, channels


async def test_publications(publisher):
    pub, channel, channels = publisher
    now = datetime.now(UTC)
    player = LinkedPlayer(1, 2, "xbox", "id", "tag", now)
    event = AchievementEvent(
        AchievementKind.ACHIEVEMENT, player, "key", now, "game", "Jogo", "Vitória", 10, 50.5
    )
    completion = AchievementEvent(AchievementKind.COMPLETION, player, "done", now)
    session = AchievementSession(player, "game", "Jogo", (event, completion))
    assert await pub.publish_session(session)
    sent = channel.send.call_args_list[0].kwargs
    assert "Jogador" in sent["content"] and "Jogo" in sent["content"]
    assert "Vitória" in sent["embeds"][0].title
    assert "10 G" in sent["embeds"][0].title and "50,5%" in sent["embeds"][0].description
    completion_sent = channel.send.call_args_list[1].kwargs
    assert "100%" in completion_sent["embeds"][0].title
    long_session = AchievementSession(player, "game", "Jogo", (event,) * 200)
    channel.send.reset_mock()
    await pub.publish_session(long_session)
    assert channel.send.call_count > 1
    assert all(len(call.kwargs["embeds"]) <= 10 for call in channel.send.call_args_list)
    milestone = AchievementEvent(AchievementKind.MILESTONE, player, "m", now, value=10000)
    assert await pub.publish_milestone(milestone)
    assert await pub.publish_invite(PlayInvite(1, "Jogo", (2, 3), ("xbox",)))
    assert await pub.publish_game_pass(1, [GamePassGame("id", "Jogo")])
    channels.get_channel.assert_any_await(1, "xbox")
    channels.get_channel.return_value = None
    assert await pub.publish_session(session) is Delivery.NOT_CONFIGURED
    channels.get_channel.return_value = 42
    channel.send.side_effect = RuntimeError("failure")
    with pytest.raises(RuntimeError):
        await pub.publish_session(session)


async def test_game_pass_isolates_guild_failures(publisher, caplog):
    pub, channel, _ = publisher
    pub.bot.guilds = [SimpleNamespace(id=1), SimpleNamespace(id=2), SimpleNamespace(id=3)]
    response = SimpleNamespace(status=403, reason="Forbidden")
    failed = SimpleNamespace(send=AsyncMock(side_effect=discord.Forbidden(response, "secret")))
    pub.channels.get_channel.side_effect = [PermissionError("secret"), 42, None]
    assert await pub.game_pass_guilds() == [2]
    assert "PermissionError" in caplog.text and "secret" not in caplog.text
    pub.channels.get_channel.side_effect = [42, 42, None]
    pub.bot.get_guild = lambda guild_id: SimpleNamespace(
        get_channel=lambda _: failed if guild_id == 1 else channel
    )
    channel.send.return_value = SimpleNamespace(id=1)
    assert not await pub.publish_game_pass(1, [GamePassGame("id", "Jogo")])
    assert await pub.publish_game_pass(2, [GamePassGame("id", "Jogo")])
    assert channel.send.await_count == 1
    assert not await pub.publish_game_pass(3, [GamePassGame("id", "Jogo")])


async def test_poller_continues_and_cancels():
    cycle = SimpleNamespace(
        platform="xbox", run=AsyncMock(side_effect=[ValueError("secret"), None])
    )
    digest = SimpleNamespace(run=AsyncMock())
    sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
    poller = AchievementPoller(cycle, digest, object(), sleep=sleep, jitter=lambda a, b: 5)
    with pytest.raises(asyncio.CancelledError):
        await poller.run()
    assert cycle.run.await_count == 2 and digest.run.await_count == 1
    sleep.assert_awaited_with(65)


async def test_poller_digest_every_ten_minutes():
    now = [0]
    cycle = SimpleNamespace(platform="generic", run=AsyncMock())
    digest = SimpleNamespace(run=AsyncMock())

    async def sleep(delay):
        assert delay == 60
        now[0] += delay
        if now[0] == 1260:
            raise asyncio.CancelledError

    poller = AchievementPoller(
        cycle, digest, sleep=sleep, jitter=lambda a, b: 0, monotonic=lambda: now[0]
    )
    with pytest.raises(asyncio.CancelledError):
        await poller.run()
    assert cycle.run.await_count == 21
    assert digest.run.await_count == 3


@pytest.mark.parametrize(
    ("error", "delay"),
    [
        (GameUnavailable("gamepass/all: HTTP 404"), 21600),
        (GameRateLimited("gamepass/all: HTTP 429"), 3600),
    ],
)
async def test_digest_backoff_keeps_cycle_running(error, delay):
    now = [0]
    cycle = SimpleNamespace(platform="steam", run=AsyncMock())
    digest = SimpleNamespace(run=AsyncMock(side_effect=[error, None]))

    async def sleep(_):
        if now[0] == 0:
            now[0] = delay - 1
        elif now[0] == delay - 1:
            now[0] = delay
        else:
            raise asyncio.CancelledError

    poller = AchievementPoller(cycle, digest, sleep=sleep, monotonic=lambda: now[0])
    with pytest.raises(asyncio.CancelledError):
        await poller.run()
    assert cycle.run.await_count == 3
    assert digest.run.await_count == 2


def test_warning_deduplication_and_safe_details(caplog):
    now = [0]
    warnings = AchievementWarnings(lambda: now[0])
    logger = logging.getLogger("test-achievement-warnings")
    for _ in range(2):
        warnings.log(logger, logging.WARNING, "xbox", "coleta", GameUnavailable("search: HTTP 404"))
        warnings.log(logger, logging.WARNING, "xbox", "publicação", ValueError("secret"))
    assert len(caplog.records) == 2
    assert "xbox: coleta: GameUnavailable: search: HTTP 404" in caplog.text
    assert "xbox: publicação: ValueError" in caplog.text
    assert "secret" not in caplog.text
    now[0] = 21600
    warnings.log(logger, logging.WARNING, "xbox", "coleta", GameUnavailable("search: HTTP 404"))
    assert len(caplog.records) == 3
    for i in range(200):
        warnings.log(logger, logging.WARNING, "xbox", str(i), ValueError())
    assert len(warnings.seen) <= 128
