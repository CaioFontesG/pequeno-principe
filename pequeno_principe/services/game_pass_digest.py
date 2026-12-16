import logging
from datetime import timedelta

from pequeno_principe.ports.achievement_repository import GamePassDigestRepository

logger = logging.getLogger(__name__)


class GamePassDigest:
    def __init__(self, platform, catalog, repository: GamePassDigestRepository, clock):
        self.platform, self.catalog, self.repository, self.clock = (
            platform,
            catalog,
            repository,
            clock,
        )

    async def _deliver(self, publisher, guilds, now):
        pending = await self.repository.pending_game_pass(
            self.platform, guilds, now - timedelta(days=7)
        )
        for guild_id, games in pending.items():
            if guild_id not in guilds:
                continue
            try:

                async def delivered(batch, guild_id=guild_id):
                    await self.repository.delivered_game_pass(self.platform, guild_id, batch)

                await publisher.publish_game_pass(guild_id, games, delivered)
            except Exception as exc:
                logger.warning("Game Pass: %s", type(exc).__name__)

    async def run(self, publisher):
        now = self.clock.now()
        guilds = await publisher.game_pass_guilds()
        last = await self.repository.last_announce(self.platform)
        if last is not None and now - last < timedelta(days=1):
            await self._deliver(publisher, guilds, now)
            return []
        try:
            ids = list(dict.fromkeys(await self.catalog.catalog()))
            seen = await self.repository.seen_ids(self.platform)
            if ids and not seen:
                await self.repository.save_seen(self.platform, ids)
                await self.repository.set_last_announce(self.platform, now)
                return []
            unseen = [item for item in ids if item not in seen][:20]
            games = await self.catalog.names(unseen) if unseen else []
            await self.repository.queue_game_pass(self.platform, games, guilds, now)
            await self.repository.set_last_announce(self.platform, now)
            return games
        finally:
            await self._deliver(publisher, guilds, now)
