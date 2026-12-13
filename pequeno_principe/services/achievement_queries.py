from pequeno_principe.ports.achievement_repository import AchievementQueryRepository


class AchievementQueries:
    """Inject bounded caches configured for 600 seconds and 60 seconds, maxsize 128."""

    def __init__(
        self,
        platform,
        provider,
        repository: AchievementQueryRepository,
        profile_cache,
        presence_cache,
        recent_games_cache,
    ):
        self.platform, self.provider, self.repository = platform, provider, repository
        self.profile_cache, self.presence_cache = profile_cache, presence_cache
        self.recent_games_cache = recent_games_cache

    async def recent_games(self, player_id):
        key = (self.platform, player_id)
        value = self.recent_games_cache.get(key)
        if value is None:
            value = await self.provider.recent_games(player_id)
            self.recent_games_cache.put(key, value)
        return value

    async def profile(self, player_id):
        key = (self.platform, player_id)
        value = self.profile_cache.get(key)
        if value is None:
            value = await self.provider.profile(player_id)
            self.profile_cache.put(key, value)
        return value

    async def online(self, guild_id):
        key = (self.platform, guild_id)
        value = self.presence_cache.get(key)
        if value is None:
            links = [
                p for p in await self.repository.links(self.platform) if p.guild_id == guild_id
            ]
            presence = (
                await self.provider.presences(list(dict.fromkeys(p.player_id for p in links)))
                if links
                else {}
            )
            value = [(p, presence[p.player_id]) for p in links if presence.get(p.player_id)]
            self.presence_cache.put(key, value)
        return value

    async def ranking(self, guild_id):
        return await self.repository.ranking(guild_id, self.platform)
