import asyncio
import time
from collections import deque
from urllib.parse import quote

import aiohttp

from pequeno_principe.domain.game_stats import (
    Match,
    Participant,
    Queue,
    Rank,
    RatedRank,
    RatedTier,
    Tier,
    Trait,
    Unit,
)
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


class SlidingWindowLimiter:
    def __init__(self, clock=time.monotonic, sleep=asyncio.sleep):
        self.clock, self.sleep = clock, sleep
        self.requests = deque()
        self.lock = asyncio.Lock()
        self.blocked_until = 0.0

    def defer(self, delay):
        self.blocked_until = max(self.blocked_until, self.clock() + delay)

    async def acquire(self):
        async with self.lock:
            while True:
                now = self.clock()
                while self.requests and self.requests[0] <= now - 120:
                    self.requests.popleft()
                delay = max(0.0, self.blocked_until - now)
                if len(self.requests) >= 100:
                    delay = max(delay, self.requests[-100] + 120 - now)
                if len(self.requests) >= 20:
                    delay = max(delay, self.requests[-20] + 1 - now)
                if delay <= 0:
                    self.requests.append(now)
                    return
                await self.sleep(delay)


class TftRiotSource:
    def __init__(
        self, api_key: str, *, session=None, limiter=None, sleep=asyncio.sleep, attempts=3
    ):
        if not api_key or attempts < 1:
            raise ValueError("Configuração Riot inválida")
        self._key = api_key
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
                raise GameNotFound("Registro não encontrado")
            if status in (401, 403):
                raise GameUnauthorized("Acesso à Riot não autorizado")
            if status == 429:
                try:
                    delay = max(0.0, float(headers.get("Retry-After", "1")))
                except ValueError:
                    delay = 1.0
                self._limiter.defer(delay)
                if attempt + 1 == self._attempts:
                    raise GameRateLimited("Limite da Riot atingido")
            elif 500 <= status < 600:
                if attempt + 1 == self._attempts:
                    raise GameUnavailable("Serviço Riot indisponível")
                await self._sleep(2**attempt)
            else:
                raise GameUnavailable("Resposta inesperada da Riot")
        raise GameUnavailable("Serviço Riot indisponível")

    async def _fetch(self, session, host, path):
        async with session.get(
            f"https://{host}.api.riotgames.com{path}",
            headers={"X-Riot-Token": self._key},
            timeout=aiohttp.ClientTimeout(total=10),
        ) as response:
            data = await response.json(content_type=None) if response.status == 200 else None
            return response.status, response.headers, data

    async def account(self, name, tag, platform="br1"):
        region = self._region(platform)
        data = await self._request(
            region,
            f"/riot/account/v1/accounts/by-riot-id/{quote(name, safe='')}/{quote(tag, safe='')}",
        )
        if not data.get("puuid"):
            raise GameUnavailable("Resposta Riot incompleta")
        return data["puuid"]

    async def ranks(self, puuid, platform="br1"):
        self._region(platform)
        data = await self._request(platform, f"/tft/league/v1/by-puuid/{quote(puuid, safe='')}")
        result = {}
        for item in data or []:
            try:
                queue = Queue(item["queueType"])
                if queue == Queue.RANKED_TFT_TURBO:
                    result[queue] = RatedRank(
                        RatedTier(item["ratedTier"]), int(item["ratedRating"])
                    )
                    continue
                tier = Tier(item["tier"])
                division = (
                    None
                    if tier in (Tier.MASTER, Tier.GRANDMASTER, Tier.CHALLENGER)
                    else item.get("rank")
                )
                result[queue] = Rank(tier, division, int(item.get("leaguePoints", 0)))
            except KeyError, TypeError, ValueError:
                continue
        return result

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
        participants = []
        for p in (data.get("info") or {}).get("participants", []):
            traits = tuple(
                Trait(t.get("name", ""), t.get("tier_current", 0), t.get("num_units", 0))
                for t in p.get("traits", [])
                if t.get("tier_current", 0) > 0
            )
            units = tuple(
                Unit(u.get("character_id", ""), u.get("tier", 0)) for u in p.get("units", [])
            )
            participants.append(
                Participant(
                    p.get("puuid", ""),
                    p.get("placement"),
                    p.get("level"),
                    traits,
                    units,
                    tuple(p.get("augments", [])),
                )
            )
        return Match((data.get("metadata") or {}).get("match_id", match_id), tuple(participants))
