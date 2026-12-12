from datetime import timedelta


class GamePassDigest:
    def __init__(self, platform, catalog, repository, clock):
        self.platform, self.catalog, self.repository, self.clock = (
            platform,
            catalog,
            repository,
            clock,
        )

    async def run(self, publish):
        now = self.clock.now()
        last = await self.repository.last_announce(self.platform)
        if last is not None and now - last < timedelta(days=1):
            return []
        ids = list(dict.fromkeys(await self.catalog.catalog()))
        if not ids:
            await self.repository.set_last_announce(self.platform, now)
            return []
        seen = await self.repository.seen_ids(self.platform)
        if not seen:
            await self.repository.save_seen(self.platform, ids)
            await self.repository.set_last_announce(self.platform, now)
            return []
        unseen = [item for item in ids if item not in seen][:20]
        games = await self.catalog.names(unseen) if unseen else []
        if not games:
            await self.repository.set_last_announce(self.platform, now)
            return []
        await publish(games)
        returned = {game.product_id for game in games}
        await self.repository.save_seen(
            self.platform, [item for item in unseen if item in returned]
        )
        await self.repository.set_last_announce(self.platform, now)
        return games
