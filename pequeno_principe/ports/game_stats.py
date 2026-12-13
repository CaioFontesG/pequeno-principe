from typing import Protocol

from pequeno_principe.domain.game_events import EventBatch, SnapshotUpdate
from pequeno_principe.domain.game_stats import (
    Achievement,
    GameLink,
    LiveGame,
    Mastery,
    Match,
    Queue,
    Rank,
    RatedRank,
)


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


class AchievementProvider(Protocol):
    async def achievements(self, puuid: str, platform: str = "br1") -> tuple[Achievement, ...]: ...


class MasteryProvider(Protocol):
    async def masteries(self, puuid: str, platform: str = "br1") -> tuple[Mastery, ...]: ...


class LiveGameProvider(Protocol):
    async def live_game(self, puuid: str, platform: str = "br1") -> LiveGame | None: ...


class GameStatsSource(AccountResolver, RankProvider, MatchHistoryProvider, Protocol):
    pass


class GameLinkReader(Protocol):
    async def get_link(self, guild_id: int, user_id: int, game: str) -> GameLink | None: ...


class AllGameLinks(Protocol):
    async def all_links(self, game: str) -> list[GameLink]: ...


class GameLinkRepository(GameLinkReader, Protocol):
    async def save_link(self, link: GameLink) -> None: ...
    async def delete_link(self, guild_id: int, user_id: int, game: str) -> bool: ...


class GuildGameLinks(Protocol):
    async def list_links(self, guild_id: int, game: str) -> list[GameLink]: ...


class GameRankReader(Protocol):
    async def get_rank(self, link: GameLink, queue: Queue) -> Rank | RatedRank | None: ...


class ServerRankingRepository(GuildGameLinks, GameRankReader, Protocol):
    pass


class GameChannelReader(Protocol):
    async def get_channel(self, guild_id: int, game: str) -> int | None: ...


class GameChannelRepository(GameChannelReader, Protocol):
    async def set_channel(self, guild_id: int, game: str, channel_id: int) -> None: ...


class AutoBetPollerLinks(AllGameLinks, GameChannelReader, Protocol):
    pass


class GamePollerRepository(AllGameLinks, GameLinkReader, GameRankReader, Protocol):
    async def get_collector_snapshot(self, link: GameLink, collector: str) -> str | None: ...
    async def save_collector_snapshot(
        self, link: GameLink, collector: str, snapshot: str
    ) -> None: ...
    async def is_baselined(self, link: GameLink) -> bool: ...
    async def was_match_processed(self, link: GameLink, match_id: str) -> bool: ...
    async def save_snapshot(
        self,
        link: GameLink,
        ranks: dict[Queue, Rank | RatedRank],
        match_ids: list[str],
        update: SnapshotUpdate | None = None,
    ) -> None: ...
    async def clear_deliveries(self, guild_id: int, game: str) -> None: ...


class EventPublisher(Protocol):
    async def publish(self, guild_id: int, game: str, batch: EventBatch) -> None: ...


class DeliveryLog(Protocol):
    async def was_delivered(self, guild_id: int, game: str, key: str) -> bool: ...
    async def mark_delivered(self, guild_id: int, game: str, key: str) -> None: ...

    async def clear_deliveries(self, guild_id: int, game: str) -> None: ...
