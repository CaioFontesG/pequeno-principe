import asyncio
from urllib.parse import quote

import aiohttp

from pequeno_principe.domain.achievements import PlayerAccount
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.infra import openxbl_mappers as maps
from pequeno_principe.infra.request_budget import Priority
from pequeno_principe.ports.achievements import PrivacyRestricted
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameUnauthorized,
    GameUnavailable,
)


class OpenXblProvider:
    platform = "xbox"

    def __init__(self, api_key, budget, *, session=None):
        self._key, self._budget, self._session = api_key, budget, session
        self._owns_session = session is None
        self._semaphore = asyncio.Semaphore(5)

    async def close(self):
        if self._owns_session and self._session is not None:
            await self._session.close()
            self._session = None

    async def _request(self, path, priority, *, player=False, body=None):
        if not self._budget.try_acquire(priority):
            raise GameRateLimited("Limite de requisições atingido")
        try:
            async with self._semaphore:
                if self._session is None:
                    self._session = aiohttp.ClientSession()
                kwargs = {
                    "headers": {"X-Authorization": self._key, "Accept": "application/json"},
                    "timeout": aiohttp.ClientTimeout(total=10),
                }
                if body is not None:
                    kwargs["json"] = body
                method = self._session.post if body is not None else self._session.get
                async with method("https://api.xbl.io" + path, **kwargs) as response:
                    self._budget.observe(response.headers)
                    status = response.status
                    if status == 429:
                        try:
                            delay = max(0.0, float(response.headers.get("Retry-After", 600)))
                        except TypeError, ValueError:
                            delay = 600
                        self._budget.defer(delay)
                        raise GameRateLimited("Limite de requisições atingido")
                    if status == 401 or (status == 403 and not player):
                        raise GameUnauthorized("Acesso não autorizado")
                    if status == 403:
                        raise PrivacyRestricted("Dados privados")
                    if status == 404:
                        raise GameNotFound("Registro não encontrado")
                    if status != 200:
                        raise GameUnavailable("Serviço indisponível")
                    data = await response.json(content_type=None)
        except aiohttp.ClientError, TimeoutError, ValueError, TypeError:
            raise GameUnavailable("Serviço indisponível") from None
        if isinstance(data, dict) and "content" in data and "code" in data:
            data = data["content"]
        return data

    @staticmethod
    def _items(data, key):
        if not isinstance(data, dict) or not isinstance(data.get(key), list):
            raise GameUnavailable("Resposta inesperada")
        return [item for item in data[key] if isinstance(item, dict)]

    async def resolve(self, name):
        data = await self._request("/api/v2/search/" + quote(name, safe=""), Priority.ACHIEVEMENTS)
        wanted = name.replace("#", "").casefold()
        for item in self._items(data, "people"):
            if str(item.get("gamertag", "")).replace("#", "").casefold() == wanted and item.get(
                "xuid"
            ):
                return PlayerAccount(self.platform, str(item["xuid"]), str(item["gamertag"]))
        raise GameNotFound("Jogador não encontrado")

    async def profile(self, player_id):
        data = await self._request(
            "/api/v2/account/" + quote(player_id, safe=""), Priority.ACHIEVEMENTS, player=True
        )
        items = self._items(data, "profileUsers")
        if not items:
            raise GameNotFound("Jogador não encontrado")
        return maps.profile(items[0], player_id)

    async def recent_games(self, player_id):
        data = await self._request(
            "/api/v2/player/titleHistory/" + quote(player_id, safe=""),
            Priority.ACHIEVEMENTS,
            player=True,
        )
        return [maps.game(x) for x in self._items(data, "titles") if x.get("titleId") is not None]

    async def achievements(self, player_id, title_id):
        path = (
            "/api/v2/achievements/player/"
            + quote(player_id, safe="")
            + "/"
            + quote(title_id, safe="")
        )
        data = await self._request(path, Priority.ACHIEVEMENTS, player=True)
        return [
            maps.achievement(x, title_id)
            for x in self._items(data, "achievements")
            if x.get("progressState") == "Achieved" and x.get("id") is not None
        ]

    async def presences(self, player_ids):
        result = dict.fromkeys(player_ids)
        for start in range(0, len(player_ids), 50):
            chunk = player_ids[start : start + 50]
            path = "/api/v2/" + ",".join(quote(x, safe="") for x in chunk) + "/presence"
            data = await self._request(path, Priority.PRESENCE, player=True)
            if not isinstance(data, list):
                raise GameUnavailable("Resposta inesperada")
            for item in data:
                if isinstance(item, dict) and str(item.get("xuid")) in result:
                    result[str(item["xuid"])] = maps.current_game(item)
        return result

    async def catalog(self):
        data = await self._request("/api/v2/gamepass/all", Priority.GAMEPASS)
        if not isinstance(data, list):
            raise GameUnavailable("Resposta inesperada")
        ids = list(
            dict.fromkeys(
                str(x["id"])
                for x in data
                if isinstance(x, dict) and x.get("id") and "siglId" not in x
            )
        )
        return ids

    async def names(self, product_ids):
        result = []
        for start in range(0, len(product_ids), 20):
            data = await self._request(
                "/api/v2/marketplace/details",
                Priority.GAMEPASS,
                body={"products": ",".join(product_ids[start : start + 20])},
            )
            for item in self._items(data, "Products"):
                props = maps.sequence(item.get("LocalizedProperties"))
                name = maps.mapping(props[0]).get("ProductTitle") if props else None
                if item.get("ProductId") and isinstance(name, str):
                    result.append(GamePassGame(str(item["ProductId"]), name))
        return result
