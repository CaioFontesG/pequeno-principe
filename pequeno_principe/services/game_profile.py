import asyncio
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass

from pequeno_principe.domain.game_stats import GameLink, Participant, Queue, Rank, RatedRank
from pequeno_principe.ports.game_names import GameNameResolver
from pequeno_principe.ports.game_stats import GameStatsRepository, MatchHistoryProvider


@dataclass(frozen=True, slots=True)
class GameProfile:
    ranks: dict[Queue, Rank | RatedRank]
    placements: tuple[int, ...]
    average: float | None
    top_four_percent: float | None
    most_used_trait: str | None


class GameProfileService:
    def __init__(
        self,
        repository: GameStatsRepository,
        history: MatchHistoryProvider,
        *,
        ttl: float = 60,
        max_entries: int = 128,
        clock=time.monotonic,
        names: GameNameResolver | None = None,
    ):
        if ttl <= 0 or max_entries <= 0:
            raise ValueError("Cache inválido")
        self.repository, self.history = repository, history
        self.ttl, self.max_entries, self.clock = ttl, max_entries, clock
        self.names = names
        self._cache = OrderedDict()
        self._lock = asyncio.Lock()

    async def profile(self, link: GameLink) -> GameProfile:
        key = (link.guild_id, link.user_id, link.game, link.puuid, link.platform)
        async with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > self.clock():
                self._cache.move_to_end(key)
                return cached[1]
            ranks = {}
            for queue in (Queue.RANKED_TFT, Queue.RANKED_TFT_DOUBLE_UP, Queue.RANKED_TFT_TURBO):
                rank = await self.repository.get_rank(link, queue)
                if rank is not None:
                    ranks[queue] = rank
            placements = []
            traits = Counter()
            for match_id in (await self.history.match_ids(link.puuid, link.platform))[:10]:
                match = await self.history.match(match_id, link.platform)
                participant = next((p for p in match.participants if p.puuid == link.puuid), None)
                if not isinstance(participant, Participant):
                    continue
                if participant.placement is not None:
                    placements.append(participant.placement)
                traits.update({trait.name for trait in participant.traits if trait.name})
            count = len(placements)
            most_used = min(traits, key=lambda name: (-traits[name], name)) if traits else None
            if most_used and self.names:
                most_used = await self.names.resolve("trait", most_used)
            profile = GameProfile(
                ranks,
                tuple(placements),
                sum(placements) / count if count else None,
                100 * sum(p <= 4 for p in placements) / count if count else None,
                most_used,
            )
            self._cache[key] = (self.clock() + self.ttl, profile)
            self._cache.move_to_end(key)
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
            return profile
