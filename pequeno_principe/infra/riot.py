import asyncio
from urllib.parse import quote

import aiohttp

from pequeno_principe.infra.game_http import GameHttpClient, SlidingWindowLimiter, retry_after
from pequeno_principe.infra.tft_mappers import map_match, map_ranks
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameUnauthorized,
    GameUnavailable,
)

PLATFORMS = {
    "br1": "americas",
    "la1": "americas",
    "la2": "americas",
    "na1": "americas",
    "euw1": "europe",
    "eun1": "europe",
    "tr1": "europe",
    "ru": "europe",
    "kr": "asia",
    "jp1": "asia",
    "oc1": "sea",
    "ph2": "sea",
    "sg2": "sea",
    "th2": "sea",
    "tw2": "sea",
    "vn2": "sea",
    "me1": "europe",
}


class RiotSource:
    def __init__(
        self, api_key: str, *, session=None, limiter=None, sleep=asyncio.sleep, attempts=3
    ):
        if not api_key or attempts < 1:
            raise ValueError("Configuração Riot inválida")
        self._key = api_key
        self._http = GameHttpClient()
        self._session = session
        self._limiter = limiter or SlidingWindowLimiter(sleep=sleep)
        self._sleep = sleep
        self._attempts = attempts

    @staticmethod
    def _region(platform):
        try:
            return PLATFORMS[platform]
        except KeyError, TypeError:
            raise ValueError("Plataforma Riot inválida") from None

    async def _request(self, host, path):
        for attempt in range(self._attempts):
            await self._limiter.acquire()
            try:
                if self._session is None:
                    async with aiohttp.ClientSession(
                        timeout=aiohttp.ClientTimeout(total=10)
                    ) as session:
                        status, headers, data = await self._fetch(session, host, path)
                else:
                    status, headers, data = await self._fetch(self._session, host, path)
            except aiohttp.ClientError, TimeoutError, ValueError:
                raise GameUnavailable("Serviço Riot indisponível") from None
            if status == 200:
                return data
            if status == 404:
                error = GameNotFound("Registro não encontrado")
                error.status = status
                raise error
            if status in (401, 403):
                error = GameUnauthorized("Acesso à Riot não autorizado")
                error.status = status
                raise error
            if status == 429:
                delay = retry_after(headers, 1.0, errors=(ValueError,))
                self._limiter.defer(delay)
                if attempt + 1 == self._attempts:
                    error = GameRateLimited("Limite da Riot atingido")
                    error.status = status
                    raise error
            elif 500 <= status < 600:
                if attempt + 1 == self._attempts:
                    error = GameUnavailable("Serviço Riot indisponível")
                    error.status = status
                    raise error
                await self._sleep(2**attempt)
            else:
                error = GameUnavailable("Resposta inesperada da Riot")
                error.status = status
                raise error
        raise GameUnavailable("Serviço Riot indisponível")

    async def _fetch(self, session, host, path):
        return await self._http.fetch(
            session, f"https://{host}.api.riotgames.com{path}", {"X-Riot-Token": self._key}
        )

    async def account(self, name, tag, platform="br1"):
        region = self._region(platform)
        if region == "sea":
            region = "americas"
        data = await self._request(
            region,
            f"/riot/account/v1/accounts/by-riot-id/{quote(name, safe='')}/{quote(tag, safe='')}",
        )
        if not isinstance(data, dict) or not data.get("puuid"):
            raise GameUnavailable("Resposta Riot incompleta")
        return data["puuid"]


class TftRiotSource(RiotSource):
    async def live_game(self, puuid, platform="br1"):
        from pequeno_principe.infra.lol_mappers import map_live_game

        self._region(platform)
        try:
            data = await self._request(
                platform, f"/lol/spectator/tft/v5/active-games/by-puuid/{quote(puuid, safe='')}"
            )
        except GameNotFound:
            return None
        game = map_live_game(data)
        return game if game.queue_id in (1100, 1130, 1160) else None

    async def ranks(self, puuid, platform="br1"):
        self._region(platform)
        data = await self._request(platform, f"/tft/league/v1/by-puuid/{quote(puuid, safe='')}")
        return map_ranks(data)

    async def match_ids(self, puuid, platform="br1"):
        return (
            await self._request(
                self._region(platform),
                f"/tft/match/v1/matches/by-puuid/{quote(puuid, safe='')}/ids",
            )
            or []
        )

    async def match(self, match_id, platform="br1"):
        data = await self._request(
            self._region(platform), f"/tft/match/v1/matches/{quote(match_id, safe='')}"
        )
        return map_match(data, match_id)
