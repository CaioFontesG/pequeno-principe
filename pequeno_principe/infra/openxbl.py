import asyncio
import math
import time
from urllib.parse import quote

import aiohttp

from pequeno_principe.domain.achievements import PlayerAccount
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.infra import openxbl_mappers as maps
from pequeno_principe.infra.game_http import retry_after
from pequeno_principe.infra.request_budget import Priority
from pequeno_principe.ports.achievements import AmbiguousPlayer, PrivacyRestricted
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameUnauthorized,
    GameUnavailable,
)


class OpenXblProvider:
    platform = "xbox"

    def __init__(self, api_key, budget, *, session=None, clock=time.monotonic):
        self._key, self._budget, self._session = api_key, budget, session
        self._owns_session = session is None
        self._semaphore = asyncio.Semaphore(5)
        self._clock = clock
        self._blocked_routes = {}

    @staticmethod
    def _raise_error(status, route, player):
        message = f"{route}: HTTP {status}"
        if status == 429:
            raise GameRateLimited(message)
        if status == 401 or (status == 403 and not player):
            raise GameUnauthorized(message)
        if status == 403:
            raise PrivacyRestricted(message)
        if status == 404:
            raise GameNotFound(message)
        raise GameUnavailable(message)

    async def close(self):
        if self._owns_session and self._session is not None:
            await self._session.close()
            self._session = None

    async def request(self, path, priority, route, *, player=False, body=None):
        now = self._clock()
        self._blocked_routes = {key: end for key, end in self._blocked_routes.items() if end > now}
        if route in self._blocked_routes:
            raise GameRateLimited(f"{route}: HTTP 429")
        if not self._budget.try_acquire(priority):
            raise GameRateLimited(f"{route}: HTTP 429")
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
                async with method("https://api.xbl.io/v2" + path, **kwargs) as response:
                    self._budget.observe(response.headers)
                    status = response.status
                    if status == 429:
                        delay = retry_after(response.headers, 600)
                        self._budget.defer(delay)
                        self._raise_error(status, route, player)
                    if status != 200:
                        self._raise_error(status, route, player)
                    data = await response.json(content_type=None)
        except aiohttp.ClientError, TimeoutError, ValueError, TypeError:
            raise GameUnavailable(f"{route}: HTTP indisponível") from None
        if isinstance(data, dict) and "code" in data:
            code = data["code"]
            if isinstance(code, str) and code.isascii() and code.isdecimal():
                code = int(code)
            if isinstance(code, int) and not isinstance(code, bool) and code >= 400:
                if code == 429:
                    content = data.get("content")
                    period = content.get("periodInSeconds") if isinstance(content, dict) else None
                    if (
                        isinstance(period, bool)
                        or not isinstance(period, (int, float))
                        or (isinstance(period, float) and not math.isfinite(period))
                        or period <= 0
                    ):
                        period = 300
                    self._blocked_routes[route] = self._clock() + min(period, 3600)
                self._raise_error(code, route, player)
            if "content" in data:
                data = data["content"]
        return data

    @staticmethod
    def _items(data, key, route):
        if not isinstance(data, dict) or not isinstance(data.get(key), list):
            raise GameUnavailable(f"{route}: HTTP 200")
        return [item for item in data[key] if isinstance(item, dict)]

    async def resolve(self, name):
        data = await self.request(
            "/search/" + quote(name.strip(), safe=""),
            Priority.ACHIEVEMENTS,
            "search",
        )

        def normalize(value):
            return "".join(c for c in value.casefold() if c != "#" and not c.isspace())

        wanted = normalize(name)
        candidates = [{}, {}, {}]
        for item in self._items(data, "people", "search"):
            xuid = item.get("xuid")
            if not isinstance(xuid, (str, int)) or isinstance(xuid, bool) or not xuid:
                continue
            classic, modern, suffix, unique = (
                item.get("gamertag"),
                item.get("modernGamertag"),
                item.get("modernGamertagSuffix"),
                item.get("uniqueModernGamertag"),
            )
            classic = classic if isinstance(classic, str) else ""
            modern = modern if isinstance(modern, str) else ""
            suffix = (
                str(suffix)
                if isinstance(suffix, (str, int)) and not isinstance(suffix, bool)
                else ""
            )
            unique = unique if isinstance(unique, str) else ""
            combined = f"{modern}#{suffix}" if modern and suffix else ""
            display = unique or combined or classic
            if not wanted or not display:
                continue
            if any(value and normalize(value) == wanted for value in (unique, combined)):
                level = 0
            elif classic and normalize(classic) == wanted:
                level = 1
            elif "#" not in name and modern and normalize(modern) == wanted:
                level = 2
            else:
                continue
            candidates[level][str(xuid)] = PlayerAccount(self.platform, str(xuid), display)
        for matches in candidates:
            if len(matches) > 1:
                raise AmbiguousPlayer("search: HTTP 200")
            if matches:
                return next(iter(matches.values()))
        raise GameNotFound("search: HTTP 200")

    async def profile(self, player_id):
        data = await self.request(
            "/account/" + quote(player_id, safe=""), Priority.ACHIEVEMENTS, "account", player=True
        )
        items = self._items(data, "profileUsers", "account")
        if not items:
            raise GameNotFound("account: HTTP 200")
        return maps.profile(items[0], player_id)

    async def recent_games(self, player_id):
        data = await self.request(
            "/player/titleHistory/" + quote(player_id, safe=""),
            Priority.ACHIEVEMENTS,
            "titleHistory",
            player=True,
        )
        return [
            maps.game(x)
            for x in self._items(data, "titles", "titleHistory")
            if x.get("titleId") is not None
        ]

    async def achievements(self, player_id, title_id):
        path = "/achievements/player/" + quote(player_id, safe="") + "/" + quote(title_id, safe="")
        data = await self.request(path, Priority.ACHIEVEMENTS, "achievements", player=True)
        return [
            maps.achievement(x, title_id)
            for x in self._items(data, "achievements", "achievements")
            if x.get("progressState") == "Achieved" and x.get("id") is not None
        ]

    async def presences(self, player_ids):
        result = dict.fromkeys(player_ids)
        for start in range(0, len(player_ids), 50):
            chunk = player_ids[start : start + 50]
            path = "/" + ",".join(quote(x, safe="") for x in chunk) + "/presence"
            data = await self.request(path, Priority.PRESENCE, "presence", player=True)
            if isinstance(data, dict) and "xuid" in data:
                data = [data]
            if not isinstance(data, list):
                raise GameUnavailable("presence: HTTP 200")
            for item in data:
                if isinstance(item, dict) and str(item.get("xuid")) in result:
                    result[str(item["xuid"])] = maps.current_game(item)
        return result

    async def catalog(self):
        data = await self.request("/gamepass/all", Priority.GAMEPASS, "gamepass/all")
        if not isinstance(data, list):
            raise GameUnavailable("gamepass/all: HTTP 200")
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
            data = await self.request(
                "/marketplace/details",
                Priority.GAMEPASS,
                "marketplace/details",
                body={"products": ",".join(product_ids[start : start + 20])},
            )
            for item in self._items(data, "Products", "marketplace/details"):
                props = maps.sequence(item.get("LocalizedProperties"))
                name = maps.mapping(props[0]).get("ProductTitle") if props else None
                if item.get("ProductId") and isinstance(name, str):
                    result.append(GamePassGame(str(item["ProductId"]), name))
        return result
