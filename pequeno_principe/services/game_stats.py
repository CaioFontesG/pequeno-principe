from pequeno_principe.domain.game_stats import GameLink, Queue, Rank
from pequeno_principe.ports.game_stats import (
    AccountResolver,
    GameChannelRepository,
    GameLinkRepository,
    ServerRankingRepository,
)


class GameLinkService:
    def __init__(self, resolver: AccountResolver, repository: GameLinkRepository, game: str):
        self.resolver = resolver
        self.repository = repository
        self.game = game

    async def link(
        self,
        guild_id: int,
        user_id: int,
        name: str,
        tag: str,
        platform: str = "br1",
        zoeira: bool | None = None,
    ) -> GameLink:
        puuid = await self.resolver.account(name, tag, platform)
        link = GameLink(guild_id, user_id, self.game, name, tag, puuid, platform, zoeira)
        await self.repository.save_link(link)
        return link

    async def unlink(self, guild_id: int, user_id: int) -> bool:
        return await self.repository.delete_link(guild_id, user_id, self.game)

    async def get_link(self, guild_id: int, user_id: int) -> GameLink | None:
        return await self.repository.get_link(guild_id, user_id, self.game)


class ServerRankingService:
    def __init__(self, repository: ServerRankingRepository, game: str, queue: Queue):
        self.repository = repository
        self.game = game
        self.queue = queue

    async def ranking(self, guild_id: int) -> list[tuple[GameLink, Rank]]:
        result = []
        for link in await self.repository.list_links(guild_id, self.game):
            rank = await self.repository.get_rank(link, self.queue)
            if isinstance(rank, Rank):
                result.append((link, rank))
        return sorted(result, key=lambda entry: entry[1].sort_key, reverse=True)


class GameChannelService:
    def __init__(self, repository: GameChannelRepository):
        self.repository = repository

    async def get_channel(self, guild_id, key):
        return await self.repository.get_channel(guild_id, key)

    async def set_channel(self, guild_id, key, channel_id):
        await self.repository.set_channel(guild_id, key, channel_id)
