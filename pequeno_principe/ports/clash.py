from typing import Protocol

from pequeno_principe.domain.clash import ClashTeam, ClashTournament
from pequeno_principe.ports.game_stats import AllGameLinks, GameLinkReader


class ClashProvider(Protocol):
    async def clash_tournaments(self, platform: str) -> tuple[ClashTournament, ...]: ...
    async def clash_players(self, puuid: str, platform: str) -> tuple[str, ...]: ...
    async def clash_team(self, team_id: str, platform: str) -> ClashTeam: ...


class ClashLinks(AllGameLinks, GameLinkReader, Protocol):
    pass


class ClashRepository(Protocol):
    async def delivered(self, guild: int, tournament: int) -> bool: ...
    async def mark_delivered(self, guild: int, tournament: int) -> None: ...


class ClashPublisher(Protocol):
    async def publish_clash(
        self, guild: int, tournament: ClashTournament, users: list[int]
    ) -> bool: ...
