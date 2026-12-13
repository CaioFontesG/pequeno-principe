import asyncio

from pequeno_principe.domain.game_stats import GameLink, LiveGame, Mastery
from pequeno_principe.ports.cache import Cache
from pequeno_principe.ports.game_stats import GuildGameLinks, LiveGameProvider, MasteryProvider

_MISSING = object()


class LolQueries:
    def __init__(
        self,
        repository: GuildGameLinks,
        mastery: MasteryProvider,
        live: LiveGameProvider,
        cache: Cache,
    ):
        self.repository, self.mastery_provider, self.live_provider = repository, mastery, live
        self._cache = cache
        self._lock = asyncio.Lock()

    def invalidate(self, guild_id: int, user_id: int) -> None:
        self._cache.remove_if(lambda key: key[1:3] == (guild_id, user_id))

    async def _query(self, kind: str, link: GameLink):
        key = (kind, link.guild_id, link.user_id, link.puuid, link.platform)
        async with self._lock:
            cached = self._cache.get(key, _MISSING)
            if cached is not _MISSING:
                return cached
            if kind == "mastery":
                result = await self.mastery_provider.masteries(link.puuid, link.platform)
            else:
                result = await self.live_provider.live_game(link.puuid, link.platform)
            self._cache.put(key, result)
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
