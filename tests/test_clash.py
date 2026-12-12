from datetime import UTC, datetime, timedelta

import pytest

from pequeno_principe.domain.clash import ClashTeam, ClashTournament
from pequeno_principe.domain.game_stats import GameLink
from pequeno_principe.infra.clash import SQLiteClashRepository
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.riot_lol import RiotApiLolProvider
from pequeno_principe.services.clash import ClashPoller


@pytest.mark.asyncio
async def test_provider_paths_and_mapping():
    calls = []

    class Response:
        status = 200
        headers = {}

        def __init__(self, data):
            self.data = data

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def json(self, **kwargs):
            return self.data

    class Session:
        def get(self, url, **kwargs):
            calls.append(url)
            if url.endswith("tournaments"):
                return Response([{"id": 7, "schedule": [{"startTime": 1800000000000}]}])
            if "/players/" in url:
                return Response([{"teamId": "team/1"}])
            return Response({"id": "team/1", "tournamentId": 7})

    provider = RiotApiLolProvider("test", session=Session())
    assert (await provider.clash_tournaments("br1"))[0].id == 7
    assert await provider.clash_players("p/1", "br1") == ("team/1",)
    assert (await provider.clash_team("team/1", "br1")).tournament_id == 7
    assert calls == [
        "https://br1.api.riotgames.com/lol/clash/v1/tournaments",
        "https://br1.api.riotgames.com/lol/clash/v1/players/by-puuid/p%2F1",
        "https://br1.api.riotgames.com/lol/clash/v1/teams/team%2F1",
    ]


@pytest.mark.asyncio
async def test_daily_delivery_and_guild_isolation(tmp_path):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    db = Database(tmp_path / "clash.sqlite")
    await db.open()
    await db.migrate()
    repo = SQLiteClashRepository(db)

    class Clock:
        def now(self):
            return now

    class Links:
        async def all_links(self, game):
            return [GameLink(1, 10, game, "a", "b", "p"), GameLink(2, 20, game, "a", "b", "other")]

        async def get_link(self, guild_id, user_id, game):
            return next(
                (
                    link
                    for link in await self.all_links(game)
                    if link.guild_id == guild_id and link.user_id == user_id
                ),
                None,
            )

    class Provider:
        async def clash_tournaments(self, platform):
            return (
                ClashTournament(7, now + timedelta(days=2)),
                ClashTournament(8, now + timedelta(days=8)),
            )

        async def clash_players(self, puuid, platform):
            return ("team",) if puuid == "p" else ()

        async def clash_team(self, team_id, platform):
            return ClashTeam(team_id, 7)

    class Publisher:
        def __init__(self):
            self.calls = []

        async def publish_clash(self, guild, tournament, users):
            self.calls.append((guild, tournament.id, users))
            return True

    publisher = Publisher()
    poller = ClashPoller(Provider(), Links(), repo, publisher, Clock())
    await poller.tick()
    await poller.tick()
    assert publisher.calls == [(1, 7, [10]), (2, 7, [])]
    await db.close()
