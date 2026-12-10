import asyncio
from weakref import WeakValueDictionary

from pequeno_principe.domain.guide import GuideEmbed
from pequeno_principe.ports.guide import GuideRepository, GuideTransport


class GuideService:
    def __init__(self, repository: GuideRepository):
        self.repository = repository
        self.locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()

    async def publish(
        self, guild_id: int, transport: GuideTransport, pages: list[list[GuideEmbed]]
    ) -> int:
        lock = self.locks.setdefault(guild_id, asyncio.Lock())
        async with lock:
            old_channel = await self.repository.channel(guild_id)
            channel = await transport.channel(old_channel)
            if channel != old_channel:
                await self.repository.set_channel(guild_id, channel)
            saved = await self.repository.messages(guild_id)
            missing = len(saved)
            for i, message_id in enumerate(saved):
                if not await transport.exists(channel, message_id):
                    missing = i
                    break
            # Delete the suffix one at a time, retaining IDs on failure for retry.
            for i in range(len(saved) - 1, min(missing, len(pages)) - 1, -1):
                await transport.delete(channel, saved[i])
                await self.repository.remove_from(guild_id, i)
                saved.pop()
            for i, page in enumerate(pages):
                if i < len(saved):
                    await transport.edit(channel, saved[i], page)
                else:
                    message_id = await transport.send(channel, page)
                    await self.repository.save(guild_id, channel, i, message_id)
            return channel
