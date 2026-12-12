import asyncio
import time
from collections import OrderedDict

from pequeno_principe.domain.game_stats import GameLink, LiveGame, Mastery
from pequeno_principe.ports.game_stats import GameStatsRepository, LiveGameProvider, MasteryProvider


class LolQueries:
    def __init__(
        self,
        repository: GameStatsRepository,
        mastery: MasteryProvider,
        live: LiveGameProvider,
        *,
        ttl: float = 30,
        max_entries: int = 256,
        clock=time.monotonic,
    ):
        if ttl <= 0 or max_entries <= 0:
            raise ValueError("Cache inválido")
        self.repository, self.mastery_provider, self.live_provider = repository, mastery, live
        self.ttl, self.max_entries, self.clock = ttl, max_entries, clock
        self._cache = OrderedDict()
        self._lock = asyncio.Lock()

    def invalidate(self, guild_id: int, user_id: int) -> None:
        for key in list(self._cache):
            if key[1:3] == (guild_id, user_id):
                del self._cache[key]

    async def _query(self, kind: str, link: GameLink):
        key = (kind, link.guild_id, link.user_id, link.puuid, link.platform)
        async with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > self.clock():
                self._cache.move_to_end(key)
                return cached[1]
            if kind == "mastery":
                result = await self.mastery_provider.masteries(link.puuid, link.platform)
            else:
                result = await self.live_provider.live_game(link.puuid, link.platform)
            self._cache[key] = (self.clock() + self.ttl, result)
            self._cache.move_to_end(key)
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
            return result

    async def masteries(self, link: GameLink) -> tuple[Mastery, ...]:
        return await self._query("mastery", link)

    async def live_games(self, guild_id: int) -> list[tuple[GameLink, LiveGame, str]]:
        result = []
        for link in await self.repository.list_links(guild_id, "lol"):
            game = await self._query("live", link)
            if game is not None:
                player = next((p for p in game.participants if p.puuid == link.puuid), None)
                result.append((link, game, player.champion if player else ""))
        return result
