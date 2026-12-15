from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.clash import DiscordClashPublisher
from pequeno_principe.bot.weekly_summary import DiscordWeeklyPublisher
from pequeno_principe.domain.clash import ClashTournament
from pequeno_principe.domain.game_stats import GameLink
from pequeno_principe.domain.weekly_summary import WeeklyAchievement
from pequeno_principe.services.clash import ClashPoller
from pequeno_principe.services.weekly_summary import WeeklySummary


class Channel:
    def __init__(self, guild, channel_id, send=True, embeds=True):
        self.guild, self.id = guild, channel_id
        self.permissions = SimpleNamespace(send_messages=send, embed_links=embeds)
        self.send = AsyncMock()

    def permissions_for(self, member):
        return self.permissions


def publishers(announcement, *, send=True, embeds=True):
    guild = SimpleNamespace(me=object())
    channels = {1: Channel(guild, 1, send, embeds), 2: Channel(guild, 2, send, embeds)}
    guild.get_channel = channels.get
    bot = SimpleNamespace(get_guild=lambda _: guild)
    store = SimpleNamespace(
        get_channel=AsyncMock(
            side_effect=lambda _, key: announcement if key == "announcements" else 2
        )
    )
    return DiscordClashPublisher(bot, store), DiscordWeeklyPublisher(bot, store), channels


@pytest.mark.parametrize("announcement, expected", [(1, 1), (None, 2)])
async def test_announcement_channel_and_fallback(announcement, expected):
    clash, weekly, channels = publishers(announcement)
    assert await clash.publish_clash(42, ClashTournament(7, datetime.now(UTC)), [])
    assert await weekly.publish_summary(42, [("LoL", "Destaques")])
    assert channels[expected].send.await_count == 2
    assert channels[3 - expected].send.await_count == 0


@pytest.mark.parametrize("send, embeds", [(False, True), (True, False)])
async def test_missing_permissions_does_not_mark_delivery(send, embeds, caplog):
    clash, weekly, channels = publishers(1, send=send, embeds=embeds)
    now = datetime(2026, 1, 5, 0, tzinfo=UTC)
    tournament = ClashTournament(7, now + timedelta(days=1))
    link = GameLink(1, 2, "lol", "a", "b", "br1")
    clock = SimpleNamespace(now=lambda: now)
    links = SimpleNamespace(all_links=AsyncMock(return_value=[link]))
    provider = SimpleNamespace(
        clash_tournaments=AsyncMock(return_value=[tournament]),
        clash_players=AsyncMock(return_value=[]),
    )
    clash_repo = SimpleNamespace(
        delivered=AsyncMock(return_value=False), mark_delivered=AsyncMock()
    )
    await ClashPoller(provider, links, clash_repo, clash, clock).tick()
    clash_repo.mark_delivered.assert_not_awaited()

    weekly_repo = SimpleNamespace(
        prune=AsyncMock(),
        guilds=AsyncMock(return_value=[1]),
        delivered=AsyncMock(return_value=False),
        matches=AsyncMock(return_value=[]),
        achievements=AsyncMock(return_value=[WeeklyAchievement(2, "steam", "Jogo", "A", None, 1)]),
        mark_delivered=AsyncMock(),
    )
    await WeeklySummary(weekly_repo, weekly, clock).tick()
    weekly_repo.mark_delivered.assert_not_awaited()
    channels[1].send.assert_not_awaited()
    assert "Sem permissão" in caplog.text
