from collections.abc import Mapping, Sequence
from typing import Protocol

from pequeno_principe.domain.steam import (
    SteamAchievement,
    SteamAchievementDefinition,
    SteamGame,
    SteamProfile,
)
from pequeno_principe.ports.achievements import PrivacyRestricted


class SteamPrivateProfile(PrivacyRestricted):
    pass


class SteamProfileResolver(Protocol):
    async def resolve_profile(self, reference: str) -> str: ...


class SteamPresenceProvider(Protocol):
    async def profiles(self, steamids: Sequence[str]) -> list[SteamProfile]: ...


class SteamLibraryProvider(Protocol):
    async def recently_played(self, steamid: str) -> list[SteamGame]: ...
    async def owned_games(self, steamid: str) -> list[SteamGame]: ...
    async def steam_level(self, steamid: str) -> int: ...


class SteamAchievementsProvider(Protocol):
    async def achievements(self, steamid: str, appid: int) -> list[SteamAchievement]: ...
    async def achievement_definitions(self, appid: int) -> list[SteamAchievementDefinition]: ...
    async def global_percentages(self, appid: int) -> Mapping[str, float]: ...


class SteamSource(
    SteamProfileResolver,
    SteamPresenceProvider,
    SteamLibraryProvider,
    SteamAchievementsProvider,
    Protocol,
):
    pass
