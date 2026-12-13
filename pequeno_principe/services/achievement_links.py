from dataclasses import dataclass

from pequeno_principe.domain.achievements import LinkedPlayer
from pequeno_principe.ports.achievement_repository import AchievementLinkRepository
from pequeno_principe.ports.game_stats import GameSourceError


@dataclass(frozen=True, slots=True)
class LinkResult:
    player: LinkedPlayer
    privacy_blocked: bool
    baseline_pending: bool


class AchievementLinks:
    def __init__(self, provider, repository: AchievementLinkRepository, collector, clock):
        self.provider, self.repository, self.collector, self.clock = (
            provider,
            repository,
            collector,
            clock,
        )

    async def link(self, guild_id, user_id, gamertag):
        account = await self.provider.resolve(gamertag)
        player = LinkedPlayer(
            guild_id, user_id, account.platform, account.player_id, account.name, self.clock.now()
        )
        await self.repository.save_link(player)
        try:
            privacy = await self.collector.collect(player)
        except GameSourceError:
            return LinkResult(player, False, True)
        return LinkResult(player, privacy, privacy)

    async def get_link(self, guild_id, user_id, platform):
        return await self.repository.get_link(guild_id, user_id, platform)

    async def unlink(self, guild_id, user_id, platform):
        return await self.repository.delete_link(guild_id, user_id, platform)
