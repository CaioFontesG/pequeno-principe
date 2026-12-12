import asyncio
import time
from collections.abc import Mapping
from types import MappingProxyType

import aiohttp

from pequeno_principe.domain.steam import IGNORED_ACHIEVEMENT_APP_IDS, parse_profile_reference
from pequeno_principe.infra.game_http import SlidingWindowLimiter
from pequeno_principe.infra.steam_mappers import (
    map_achievement,
    map_definition,
    map_game,
    map_percentages,
    map_profile,
)
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameUnauthorized,
    GameUnavailable,
)
from pequeno_principe.ports.steam import SteamPrivateProfile


class SteamWebApiProvider:
    def __init__(
        self,
        api_key,
        *,
        session=None,
        limiter=None,
        sleep=asyncio.sleep,
        attempts=3,
        clock=time.monotonic,
        cache_size=256,
    ):
        if not api_key or attempts < 1:
            raise ValueError("Configuração Steam inválida")
        self._key = api_key
        self._session = session
        self._limiter = limiter or SlidingWindowLimiter(
            clock=clock, sleep=sleep, windows=((10, 1), (300, 300))
        )
        self._sleep, self._attempts = sleep, attempts
        self._schemas = TtlCache(7 * 86400, cache_size, clock)
        self._percentages = TtlCache(86400, cache_size, clock)

    async def _fetch(self, session, path, params):
        async with session.get(
            "https://api.steampowered.com/" + path,
            params=params,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as response:
            try:
                data = await response.json(content_type=None)
            except ValueError, aiohttp.ContentTypeError:
                data = None
            return response.status, response.headers, data

    async def _request(
        self, path, params, *, authenticated=True, achievements=False, global_percentages=False
    ):
        params = dict(params)
        if authenticated:
            params["key"] = self._key
        for attempt in range(self._attempts):
            await self._limiter.acquire()
            failed = False
            try:
                if self._session is None:
                    async with aiohttp.ClientSession() as session:
                        status, headers, data = await self._fetch(session, path, params)
                else:
                    status, headers, data = await self._fetch(self._session, path, params)
            except aiohttp.ClientError, TimeoutError, ValueError:
                failed = True
            if failed:
                raise GameUnavailable("Serviço Steam indisponível")
            if status == 200:
                return data
            if global_percentages and status in (400, 403):
                return {"achievementpercentages": {"achievements": []}}
            error = ""
            if isinstance(data, dict) and isinstance(data.get("playerstats"), dict):
                error = str(data["playerstats"].get("error", "")).lower()
            if (
                achievements
                and status == 403
                and "profile" in error
                and ("private" in error or "not public" in error)
            ):
                raise SteamPrivateProfile("Perfil Steam privado")
            if achievements and status == 400 and "requested app has no stats" in error:
                return {"playerstats": {"achievements": []}}
            if status in (401, 403):
                raise GameUnauthorized("Acesso à Steam não autorizado")
            if status == 404:
                raise GameNotFound("Registro Steam não encontrado")
            if status == 429:
                try:
                    delay = max(0.0, float(headers.get("Retry-After", "1")))
                except ValueError, TypeError:
                    delay = 1.0
                self._limiter.defer(delay)
                if attempt + 1 == self._attempts:
                    raise GameRateLimited("Limite Steam atingido")
            elif 500 <= status < 600:
                if attempt + 1 == self._attempts:
                    raise GameUnavailable("Serviço Steam indisponível")
                await self._sleep(2**attempt)
            else:
                raise GameUnavailable("Resposta Steam inesperada")
        raise GameUnavailable("Serviço Steam indisponível")

    @staticmethod
    def _object(data, key):
        if not isinstance(data, dict) or not isinstance(data.get(key), dict):
            raise GameUnavailable("Resposta Steam inválida")
        return data[key]

    @staticmethod
    def _list(data, key):
        value = data.get(key, [])
        if not isinstance(value, list):
            raise GameUnavailable("Resposta Steam inválida")
        return value

    async def resolve_profile(self, reference):
        kind, value = parse_profile_reference(reference)
        if kind == "steamid":
            return value
        data = self._object(
            await self._request("ISteamUser/ResolveVanityURL/v1/", {"vanityurl": value}), "response"
        )
        if data.get("success") == 42:
            raise GameNotFound("Perfil Steam não encontrado")
        steamid = data.get("steamid")
        if (
            data.get("success") != 1
            or not isinstance(steamid, str)
            or len(steamid) != 17
            or not steamid.isascii()
            or not steamid.isdecimal()
        ):
            raise GameUnavailable("Resposta Steam inválida")
        return steamid

    async def profiles(self, steamids):
        result = []
        for start in range(0, len(steamids), 100):
            data = self._object(
                await self._request(
                    "ISteamUser/GetPlayerSummaries/v2/",
                    {"steamids": ",".join(steamids[start : start + 100])},
                ),
                "response",
            )
            result.extend(map_profile(item) for item in self._list(data, "players"))
        return result

    async def recently_played(self, steamid):
        data = self._object(
            await self._request("IPlayerService/GetRecentlyPlayedGames/v1/", {"steamid": steamid}),
            "response",
        )
        if not data:
            raise SteamPrivateProfile("Perfil Steam privado")
        return [map_game(item) for item in self._list(data, "games")]

    async def owned_games(self, steamid):
        data = self._object(
            await self._request(
                "IPlayerService/GetOwnedGames/v1/",
                {"steamid": steamid, "include_appinfo": 1, "include_played_free_games": 1},
            ),
            "response",
        )
        if not data:
            raise SteamPrivateProfile("Biblioteca Steam privada")
        if "game_count" not in data:
            raise GameUnavailable("Resposta Steam inválida")
        return [map_game(item) for item in self._list(data, "games")]

    async def steam_level(self, steamid):
        data = self._object(
            await self._request("IPlayerService/GetSteamLevel/v1/", {"steamid": steamid}),
            "response",
        )
        if not data:
            raise SteamPrivateProfile("Perfil Steam privado")
        level = data.get("player_level")
        if not isinstance(level, int) or isinstance(level, bool) or level < 0:
            raise GameUnavailable("Resposta Steam inválida")
        return level

    async def achievements(self, steamid, appid):
        if appid in IGNORED_ACHIEVEMENT_APP_IDS:
            return []
        data = self._object(
            await self._request(
                "ISteamUserStats/GetPlayerAchievements/v1/",
                {"steamid": steamid, "appid": appid},
                achievements=True,
            ),
            "playerstats",
        )
        items = self._list(data, "achievements")
        if not all(isinstance(item, dict) for item in items):
            raise GameUnavailable("Resposta Steam inválida")
        game_name = str(data.get("gameName") or "")
        return [
            map_achievement(item, appid, game_name) for item in items if item.get("achieved") == 1
        ]

    async def achievement_definitions(self, appid):
        cached = self._schemas.get(appid)
        if cached is None:
            data = self._object(
                await self._request(
                    "ISteamUserStats/GetSchemaForGame/v2/", {"appid": appid, "l": "brazilian"}
                ),
                "game",
            )
            stats = data.get("availableGameStats", {})
            if not isinstance(stats, dict):
                raise GameUnavailable("Resposta Steam inválida")
            cached = tuple(map_definition(item) for item in self._list(stats, "achievements"))
            self._schemas.put(appid, cached)
        return list(cached)

    async def global_percentages(self, appid) -> Mapping[str, float]:
        cached = self._percentages.get(appid)
        if cached is None:
            data = self._object(
                await self._request(
                    "ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/",
                    {"gameid": appid},
                    authenticated=False,
                    global_percentages=True,
                ),
                "achievementpercentages",
            )
            cached = MappingProxyType(map_percentages(self._list(data, "achievements")))
            self._percentages.put(appid, cached)
        return cached
