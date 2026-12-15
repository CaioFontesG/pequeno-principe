import asyncio
from collections import Counter
from dataclasses import dataclass

from pequeno_principe.domain.game_stats import GameLink, LolParticipant, Queue, Rank
from pequeno_principe.ports.cache import Cache
from pequeno_principe.ports.game_stats import GameRankReader, MatchHistoryProvider


@dataclass(frozen=True, slots=True)
class LolProfile:
    ranks: dict[Queue, Rank]
    matches: tuple[LolParticipant, ...]
    winrate: float | None
    champions: tuple[tuple[str, int], ...]


class LolProfileService:
    def __init__(
        self,
        repository: GameRankReader,
        history: MatchHistoryProvider,
        cache: Cache,
    ):
        self.repository, self.history = repository, history
        self._cache = cache
        self._lock = asyncio.Lock()

    def invalidate(self, guild_id: int, user_id: int) -> None:
        self._cache.remove_if(lambda key: key[:2] == (guild_id, user_id))

    async def profile(self, link: GameLink) -> LolProfile:
        key = (link.guild_id, link.user_id, link.puuid, link.platform)
        async with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                return cached
            ranks = {}
            for queue in (Queue.RANKED_SOLO_5x5, Queue.RANKED_FLEX_SR):
                rank = await self.repository.get_rank(link, queue)
                if isinstance(rank, Rank):
                    ranks[queue] = rank
            matches = []
            for match_id in await self.history.match_ids(link.puuid, link.platform):
                match = await self.history.match(match_id, link.platform)
                if match.queue not in (Queue.RANKED_SOLO_5x5, Queue.RANKED_FLEX_SR):
                    continue
                participant = next((p for p in match.participants if p.puuid == link.puuid), None)
                if isinstance(participant, LolParticipant):
                    matches.append(participant)
                    if len(matches) == 10:
                        break
            champions = Counter(p.champion for p in matches if p.champion)
            profile = LolProfile(
                ranks,
                tuple(matches),
                100 * sum(p.win for p in matches) / len(matches) if matches else None,
                tuple(sorted(champions.items(), key=lambda item: (-item[1], item[0]))),
            )
            self._cache.put(key, profile)
            return profile
