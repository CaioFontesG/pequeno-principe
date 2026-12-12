from typing import Protocol

from pequeno_principe.domain.game_stats import GameLink, Match, Queue, Rank, RatedRank


class GameSourceError(Exception):
    pass


class GameNotFound(GameSourceError):
    pass


class GameRateLimited(GameSourceError):
    pass


class GameUnavailable(GameSourceError):
    pass


class GameUnauthorized(GameSourceError):
    pass


class AccountResolver(Protocol):
    async def account(self, name: str, tag: str, platform: str = "br1") -> str: ...


class RankProvider(Protocol):
    async def ranks(self, puuid: str, platform: str = "br1") -> dict[Queue, Rank | RatedRank]: ...


class MatchHistoryProvider(Protocol):
    async def match_ids(self, puuid: str, platform: str = "br1") -> list[str]: ...
    async def match(self, match_id: str, platform: str = "br1") -> Match: ...


class GameStatsSource(AccountResolver, RankProvider, MatchHistoryProvider, Protocol):
    pass


class GameStatsRepository(Protocol):
    async def save_link(self, link: GameLink) -> None: ...
    async def get_link(self, guild_id: int, user_id: int, game: str) -> GameLink | None: ...
    async def delete_link(self, guild_id: int, user_id: int, game: str) -> bool: ...
    async def list_links(self, guild_id: int, game: str) -> list[GameLink]: ...
    async def save_rank(self, link: GameLink, queue: Queue, rank: Rank | RatedRank) -> None: ...
    async def get_rank(self, link: GameLink, queue: Queue) -> Rank | RatedRank | None: ...
    async def mark_match(self, link: GameLink, match_id: str) -> bool: ...
    async def latest_match(self, link: GameLink) -> str | None: ...
    async def set_channel(self, guild_id: int, game: str, channel_id: int) -> None: ...
    async def get_channel(self, guild_id: int, game: str) -> int | None: ...
