from datetime import datetime, timedelta
from typing import Protocol

from pequeno_principe.domain.achievements import (
    GameProgress,
    PlayerAccount,
    PlayerProfile,
    UnlockedAchievement,
)
from pequeno_principe.ports.game_stats import GameNotFound, GameSourceError


class AmbiguousPlayer(GameNotFound):
    """More than one player matches the supplied name."""


class PrivacyRestricted(GameSourceError):
    """The player's privacy settings hide the requested data."""


class PlayerResolver(Protocol):
    async def resolve(self, name: str) -> PlayerAccount: ...


class ProfileProvider(Protocol):
    async def profile(self, player_id: str) -> PlayerProfile: ...


class GameHistoryProvider(Protocol):
    async def recent_games(self, player_id: str) -> list[GameProgress]: ...


class AchievementReader(Protocol):
    async def achievements(self, player_id: str, title_id: str) -> list[UnlockedAchievement]: ...


class PresenceProvider(Protocol):
    async def presences(self, player_ids: list[str]) -> dict[str, str | None]: ...


class PlatformAchievementProvider(
    PlayerResolver, ProfileProvider, GameHistoryProvider, AchievementReader, Protocol
):
    pass


class InviteCooldowns(Protocol):
    async def try_claim(
        self, guild_id: int, title_key: str, now: datetime, cooldown: timedelta
    ) -> bool: ...
