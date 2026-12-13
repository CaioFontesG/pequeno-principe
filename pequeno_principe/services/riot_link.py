from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from pequeno_principe.domain.game_stats import GameLink
from pequeno_principe.ports.game_stats import GameLinkRepository, GameNotFound, GameSourceError
from pequeno_principe.ports.riot_link import RiotGameLinker


class LinkStatus(StrEnum):
    LINKED = "linked"
    UPDATED = "updated"
    NOT_CONFIGURED = "not_configured"
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class RiotGameStrategy:
    game: str
    service: RiotGameLinker | None
    after_change: Callable[[int, int], None] | None = None


@dataclass(frozen=True, slots=True)
class RiotLinkResult:
    game: str
    status: LinkStatus
    previous: GameLink | None = None
    current: GameLink | None = None


class RiotLinkService:
    def __init__(self, repository: GameLinkRepository, strategies: Sequence[RiotGameStrategy]):
        self.repository = repository
        self.strategies = tuple(strategies)

    async def link(
        self,
        guild_id: int,
        user_id: int,
        name: str,
        tag: str,
        platform: str = "br1",
        zoeira: bool | None = None,
    ) -> list[RiotLinkResult]:
        results = []
        for strategy in self.strategies:
            previous = await self.repository.get_link(guild_id, user_id, strategy.game)
            if strategy.service is None:
                results.append(
                    RiotLinkResult(strategy.game, LinkStatus.NOT_CONFIGURED, previous, previous)
                )
                continue
            try:
                current = await strategy.service.link(
                    guild_id, user_id, name, tag, platform, zoeira
                )
            except GameNotFound:
                results.append(
                    RiotLinkResult(strategy.game, LinkStatus.NOT_FOUND, previous, previous)
                )
                continue
            except GameSourceError:
                results.append(
                    RiotLinkResult(strategy.game, LinkStatus.UNAVAILABLE, previous, previous)
                )
                continue
            current = await self.repository.get_link(guild_id, user_id, strategy.game) or current
            status = (
                LinkStatus.UPDATED
                if previous
                and (previous.puuid, previous.platform) == (current.puuid, current.platform)
                else LinkStatus.LINKED
            )
            if strategy.after_change:
                strategy.after_change(guild_id, user_id)
            results.append(RiotLinkResult(strategy.game, status, previous, current))
        return results

    async def unlink(self, guild_id: int, user_id: int) -> dict[str, bool]:
        result = {}
        for strategy in self.strategies:
            result[strategy.game] = await self.repository.delete_link(
                guild_id, user_id, strategy.game
            )
            if result[strategy.game] and strategy.after_change:
                strategy.after_change(guild_id, user_id)
        return result
