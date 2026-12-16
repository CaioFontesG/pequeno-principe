from datetime import UTC, datetime

from pequeno_principe.domain.achievements import (
    GameProgress,
    PlayerAccount,
    PlayerProfile,
    UnlockedAchievement,
)
from pequeno_principe.domain.images import https_url
from pequeno_principe.domain.steam import IGNORED_ACHIEVEMENT_APP_IDS
from pequeno_principe.ports.game_stats import GameNotFound
from pequeno_principe.ports.steam import SteamPrivateProfile, SteamSource


class SteamAchievementProvider:
    platform = "steam"

    def __init__(self, source: SteamSource):
        self._source = source

    async def _profile(self, player_id: str):
        profiles = await self._source.profiles([player_id])
        profile = next((profile for profile in profiles if profile.steamid == player_id), None)
        if profile is None:
            raise GameNotFound("Perfil Steam não encontrado")
        return profile

    async def resolve(self, name: str) -> PlayerAccount:
        try:
            player_id = await self._source.resolve_profile(name)
        except ValueError:
            raise GameNotFound("Perfil Steam não encontrado") from None
        profile = await self._profile(player_id)
        return PlayerAccount(self.platform, player_id, profile.name)

    async def profile(self, player_id: str) -> PlayerProfile:
        profile = await self._profile(player_id)
        try:
            level = await self._source.steam_level(player_id)
        except SteamPrivateProfile:
            level = None
        return PlayerProfile(player_id, profile.name, level, profile.avatar or None)

    async def recent_games(self, player_id: str) -> list[GameProgress]:
        result = []
        for game in await self._source.recently_played(player_id):
            if game.appid in IGNORED_ACHIEVEMENT_APP_IDS:
                continue
            unlocked = await self._source.achievements(player_id, game.appid)
            definitions = await self._source.achievement_definitions(game.appid)
            result.append(
                GameProgress(
                    str(game.appid),
                    game.name,
                    len(unlocked),
                    len(definitions) or None,
                    None,
                    None,
                    None,
                    f"https://cdn.cloudflare.steamstatic.com/steam/apps/{game.appid}/header.jpg",
                )
            )
        return result

    async def achievements(self, player_id: str, title_id: str) -> list[UnlockedAchievement]:
        if not title_id.isascii() or not title_id.isdecimal():
            return []
        appid = int(title_id)
        if appid in IGNORED_ACHIEVEMENT_APP_IDS:
            return []
        achievements = await self._source.achievements(player_id, appid)
        if not achievements:
            return []
        definitions = await self._source.achievement_definitions(appid)
        names = {definition.apiname: definition.name for definition in definitions}
        icons = {definition.apiname: https_url(definition.icon) for definition in definitions}
        descriptions = {
            definition.apiname: (definition.description or "").strip()[:300] or None
            for definition in definitions
        }
        percentages = await self._source.global_percentages(appid)
        epoch = datetime.fromtimestamp(0, UTC)
        return [
            UnlockedAchievement(
                achievement.apiname,
                title_id,
                achievement.game_name or title_id,
                names.get(achievement.apiname) or achievement.apiname,
                None,
                percentages.get(achievement.apiname),
                achievement.unlocktime if achievement.unlocktime != epoch else None,
                icons.get(achievement.apiname),
                descriptions.get(achievement.apiname),
            )
            for achievement in achievements
        ]

    async def presences(self, player_ids: list[str]) -> dict[str, str | None]:
        result = dict.fromkeys(player_ids)
        if player_ids:
            for profile in await self._source.profiles(player_ids):
                if profile.steamid in result:
                    result[profile.steamid] = profile.game_name
        return result
