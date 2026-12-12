import time
from collections import OrderedDict
from urllib.parse import quote

from pequeno_principe.infra.lol_mappers import (
    map_achievements,
    map_live_game,
    map_masteries,
    map_match,
    map_ranks,
)
from pequeno_principe.infra.riot import RiotSource
from pequeno_principe.ports.game_stats import GameNotFound, GameUnavailable


class RiotApiLolProvider(RiotSource):
    def __init__(self, api_key, *, clock=time.monotonic, **kwargs):
        super().__init__(api_key, **kwargs)
        self._clock = clock
        self._configs = OrderedDict()

    async def account(self, name, tag, platform="br1"):
        self._region(platform)
        data = await self._request(
            "americas",
            f"/riot/account/v1/accounts/by-riot-id/{quote(name, safe='')}/{quote(tag, safe='')}",
        )
        if not isinstance(data, dict) or not data.get("puuid"):
            raise GameUnavailable("Resposta Riot incompleta")
        return data["puuid"]

    async def ranks(self, puuid, platform="br1"):
        self._region(platform)
        return map_ranks(
            await self._request(
                platform, f"/lol/league/v4/entries/by-puuid/{quote(puuid, safe='')}"
            )
        )

    async def match_ids(self, puuid, platform="br1"):
        region = self._region(platform)
        path = f"/lol/match/v5/matches/by-puuid/{quote(puuid, safe='')}/ids"
        ids = []
        for queue in (420, 440):
            data = await self._request(region, f"{path}?queue={queue}")
            if isinstance(data, list):
                ids.extend(item for item in data if isinstance(item, str))

        def order(match_id):
            suffix = match_id.rpartition("_")[2]
            return int(suffix) if suffix.isdecimal() else -1

        return sorted(dict.fromkeys(ids), key=order, reverse=True)[:5]

    async def match(self, match_id, platform="br1"):
        data = await self._request(
            self._region(platform), f"/lol/match/v5/matches/{quote(match_id, safe='')}"
        )
        return map_match(data, match_id)

    async def masteries(self, puuid, platform="br1"):
        self._region(platform)
        return map_masteries(
            await self._request(
                platform,
                f"/lol/champion-mastery/v4/champion-masteries/by-puuid/{quote(puuid, safe='')}",
            )
        )

    async def achievements(self, puuid, platform="br1"):
        self._region(platform)
        data = await self._request(
            platform, f"/lol/challenges/v1/player-data/{quote(puuid, safe='')}"
        )
        cached = self._configs.get(platform)
        if not cached or cached[0] <= self._clock():
            configs = await self._request(platform, "/lol/challenges/v1/challenges/config")
            configs = (
                {
                    item["id"]: item
                    for item in configs
                    if isinstance(item, dict) and isinstance(item.get("id"), int)
                }
                if isinstance(configs, list)
                else {}
            )
            self._configs[platform] = (self._clock() + 86400, configs)
        self._configs.move_to_end(platform)
        while len(self._configs) > 16:
            self._configs.popitem(last=False)
        return map_achievements(data, self._configs[platform][1])

    async def live_game(self, puuid, platform="br1"):
        self._region(platform)
        try:
            data = await self._request(
                platform, f"/lol/spectator/v5/active-games/by-summoner/{quote(puuid, safe='')}"
            )
        except GameNotFound:
            return None
        game = map_live_game(data)
        return game if game.queue_id in (420, 440) else None
