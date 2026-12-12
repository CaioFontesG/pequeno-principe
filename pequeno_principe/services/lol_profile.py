import asyncio
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass

from pequeno_principe.domain.game_stats import GameLink, LolParticipant, Queue, Rank
from pequeno_principe.ports.game_stats import GameStatsRepository, MatchHistoryProvider


@dataclass(frozen=True, slots=True)
class LolProfile:
    ranks: dict[Queue, Rank]
    matches: tuple[LolParticipant, ...]
    winrate: float | None
    champions: tuple[tuple[str, int], ...]


class LolProfileService:
    def __init__(
        self,
        repository: GameStatsRepository,
        history: MatchHistoryProvider,
        *,
        ttl: float = 60,
        max_entries: int = 128,
        clock=time.monotonic,
    ):
        if ttl <= 0 or max_entries <= 0:
            raise ValueError("Cache inválido")
        self.repository, self.history = repository, history
        self.ttl, self.max_entries, self.clock = ttl, max_entries, clock
        self._cache = OrderedDict()
        self._lock = asyncio.Lock()

    def invalidate(self, guild_id: int, user_id: int) -> None:
        for key in list(self._cache):
            if key[:2] == (guild_id, user_id):
                del self._cache[key]

    async def profile(self, link: GameLink) -> LolProfile:
        key = (link.guild_id, link.user_id, link.puuid, link.platform)
        async with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > self.clock():
                self._cache.move_to_end(key)
                return cached[1]
            ranks = {}
            for queue in (Queue.RANKED_SOLO_5x5, Queue.RANKED_FLEX_SR):
                rank = await self.repository.get_rank(link, queue)
                if isinstance(rank, Rank):
                    ranks[queue] = rank
            matches = []
            for match_id in (await self.history.match_ids(link.puuid, link.platform))[:10]:
                match = await self.history.match(match_id, link.platform)
                participant = next((p for p in match.participants if p.puuid == link.puuid), None)
                if isinstance(participant, LolParticipant):
                    matches.append(participant)
            champions = Counter(p.champion for p in matches if p.champion)
            profile = LolProfile(
                ranks,
                tuple(matches),
                100 * sum(p.win for p in matches) / len(matches) if matches else None,
                tuple(sorted(champions.items(), key=lambda item: (-item[1], item[0]))),
            )
            self._cache[key] = (self.clock() + self.ttl, profile)
            self._cache.move_to_end(key)
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
            return profile
