from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from test_steam_source import Limiter, Response

from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.play_together import NowPlaying
from pequeno_principe.infra.steam import SteamWebApiProvider
from pequeno_principe.services.achievement_cycle import AchievementCycle

PLAYER = "76561198000000000"


class SteamHttp:
    def __init__(self):
        self.count = 1
        self.private = False
        self.empty = False
        self.calls = []
        self.unlock_time = 0

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if "GetPlayerSummaries" in url:
            data = {
                "response": {
                    "players": [
                        {"steamid": PLAYER, "personaname": "Pessoa", "gameextrainfo": "Jogo"}
                    ]
                }
            }
        elif "GetRecentlyPlayedGames" in url:
            data = {
                "response": {}
                if self.private
                else {"total_count": 0}
                if self.empty
                else {
                    "total_count": 2,
                    "games": [{"appid": 730, "name": "CS2"}, {"appid": 1, "name": "Jogo"}],
                }
            }
        elif "GetSteamLevel" in url:
            data = {"response": {"player_level": 42}}
        elif "GetPlayerAchievements" in url:
            items = [{"apiname": "old", "achieved": 1, "unlocktime": 1}]
            if self.count > 1:
                items.append({"apiname": "new", "achieved": 1, "unlocktime": self.unlock_time})
            data = {"playerstats": {"gameName": "Jogo", "achievements": items}}
        elif "GetSchemaForGame" in url:
            data = {
                "game": {
                    "availableGameStats": {
                        "achievements": [
                            {"name": "old"},
                            {"name": "new", "displayName": "Rara"},
                            {"name": "later"},
                        ]
                    }
                }
            }
        elif "GetGlobalAchievementPercentages" in url:
            data = {"achievementpercentages": {"achievements": [{"name": "new", "percent": 4}]}}
        else:
            raise AssertionError(url)
        return Response(200, data)


def settings(path, key=None):
    return Settings(
        discord_token="token",
        database_path=path,
        timezone="UTC",
        log_level="INFO",
        ytdlp_cookies=None,
        steam_api_key=key,
    )


def test_container_steam_switch(tmp_path):
    disabled = Container(settings(tmp_path / "off.db"))
    disabled.create_bot()
    assert disabled.steam_source is disabled.steam_links is disabled.steam_queries is None
    assert disabled.steam_poller is None
    enabled = Container(settings(tmp_path / "on.db", "key"))
    enabled.create_bot()
    assert enabled.steam_poller in enabled.pollers
    assert enabled.steam_poller.cycle.play_together is enabled.play_together


async def test_full_steam_cycle(tmp_path):
    container = Container(settings(tmp_path / "db", "key"))
    http = SteamHttp()
    container.steam_provider._source = SteamWebApiProvider("key", session=http, limiter=Limiter())
    now = datetime(2025, 1, 1, tzinfo=UTC)
    clock = SimpleNamespace(now=lambda: now)
    container.steam_links.clock = container.steam_collector.clock = clock
    container.play_together._clock = clock
    await container.database.open()
    try:
        await container.database.migrate()
        result = await container.steam_links.link(1, 10, PLAYER)
        assert not result.privacy_blocked
        assert await container.steam_repository.pending("steam") == []
        assert await container.steam_queries.ranking(1) == [(10, "Pessoa", 42)]
        assert not any(call[1]["params"].get("appid") == 730 for call in http.calls)

        async def publish_session(session, coins, delivered):
            await delivered(session.events)
            return True

        publisher = SimpleNamespace(
            publish_session=AsyncMock(side_effect=publish_session),
            publish_milestone=AsyncMock(return_value=True),
            publish_invite=AsyncMock(return_value=True),
        )
        cycle = AchievementCycle(
            "steam",
            container.steam_provider,
            container.steam_repository,
            container.steam_collector,
            container.play_together,
            publisher,
            clock,
        )
        now += timedelta(minutes=1)
        http.count = 2
        http.unlock_time = int(now.timestamp())
        now += timedelta(minutes=31)
        await container.play_together.update("xbox", 1, [NowPlaying(1, 20, "xbox", "Jogo")])
        await cycle.run()
        await cycle.run()
        assert publisher.publish_session.await_count == 1
        event = publisher.publish_session.await_args.args[0].events[0]
        assert event.name == "Rara" and event.rarity == Rarity.RARE
        invite = publisher.publish_invite.await_args.args[0]
        assert invite.user_ids == (10, 20) and invite.platforms == ("steam", "xbox")

        http.empty = True
        empty = await container.steam_links.link(1, 11, PLAYER)
        assert not empty.privacy_blocked
        assert (await container.steam_repository.state(empty.player))[:2] == (True, False)
        http.private = True
        private = await container.steam_links.link(1, 12, PLAYER)
        assert private.privacy_blocked and private.baseline_pending
    finally:
        await container.database.close()
