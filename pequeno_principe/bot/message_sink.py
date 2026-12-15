import asyncio

import discord

from pequeno_principe.bot.responses import embed


async def resolve_channel(bot, channels, guild_id, key):
    guild = bot.get_guild(guild_id)
    if guild is None:
        return None
    channel_id = await channels.get_channel(guild_id, key)
    return guild.get_channel(channel_id) if channel_id else None


class DiscordMessageSink:
    def __init__(self, bot, channels, *, spacing=1.0, sleep=asyncio.sleep):
        self.bot, self.channels = bot, channels
        self.spacing, self.sleep = spacing, sleep
        self._locks = {}
        self._users = {}

    async def send(self, guild_id, channel_key, header, cards):
        key = (guild_id, channel_key)
        lock = self._locks.setdefault(key, asyncio.Lock())
        self._users[key] = self._users.get(key, 0) + 1
        try:
            async with lock:
                channel = await resolve_channel(self.bot, self.channels, guild_id, channel_key)
                if channel is None:
                    return False
                embeds = []
                for card in cards:
                    item = embed(card.description, title=card.title)
                    if card.image_url:
                        item.set_thumbnail(url=card.image_url)
                    embeds.append(item)
                await channel.send(
                    content=header, embeds=embeds, allowed_mentions=discord.AllowedMentions.none()
                )
                await self.sleep(self.spacing)
                return True
        finally:
            self._users[key] -= 1
            if not self._users[key]:
                del self._users[key]
                self._locks.pop(key, None)
