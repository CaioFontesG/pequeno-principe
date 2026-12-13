from pequeno_principe.domain.game_following import normalize_name
from pequeno_principe.ports.core import Clock
from pequeno_principe.ports.game_following import GameFollowingRepository


class GameFollowingService:
    def __init__(self, repository: GameFollowingRepository, clock: Clock):
        self.repository = repository
        self.clock = clock

    async def follow(self, guild, user, name):
        key, display = normalize_name(name)
        return await self.repository.follow(guild, user, key, display)

    async def leave(self, guild, user, name):
        key, _ = normalize_name(name)
        return await self.repository.leave(guild, user, key)

    async def claim(self, guild, user, name):
        key, _ = normalize_name(name)
        return await self.repository.claim(guild, user, key, int(self.clock.now().timestamp()))

    async def list_followed_games(self, guild):
        return await self.repository.list_games(guild)

    async def list_followers(self, guild, key):
        return await self.repository.followers(guild, key)

    async def remove_member_follows(self, guild, user):
        return await self.repository.remove_member(guild, user)
