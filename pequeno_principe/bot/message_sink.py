import asyncio
import logging

import discord

from pequeno_principe.bot.responses import embed

log = logging.getLogger(__name__)


async def resolve_channel(bot, channels, guild_id, key):
    guild = bot.get_guild(guild_id)
    if guild is None:
        return None
    channel_id = await channels.get_channel(guild_id, key)
    return guild.get_channel(channel_id) if channel_id else None


async def resolve_announcement_channel(bot, channels, guild_id, fallback="achievements"):
    key = "announcements" if await channels.get_channel(guild_id, "announcements") else fallback
    return await resolve_channel(bot, channels, guild_id, key)


async def send_announcement(channel, message):
    if channel is None:
        return False
    member = channel.guild.me
    permissions = channel.permissions_for(member) if member is not None else None
    if permissions is None or not permissions.send_messages or not permissions.embed_links:
        log.warning("Sem permissão para enviar anúncio com embed no canal %s", channel.id)
        return False
    try:
        await channel.send(embed=message, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        log.warning("Falha ao enviar anúncio no canal %s", channel.id, exc_info=True)
        return False
    return True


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
                    item = embed(
                        card.description, title=card.title, color=card.color, footer=card.footer
                    )
                    if card.image_url:
                        item.set_thumbnail(url=card.image_url)
                    if card.hero_url:
                        item.set_image(url=card.hero_url)
                    for name, value, inline in card.fields:
                        item.add_field(name=name, value=value, inline=inline)
                    embeds.append(item)
                await channel.send(
                    content=header,
                    embeds=embeds,
                    allowed_mentions=discord.AllowedMentions(
                        users=[
                            discord.Object(id=user_id)
                            for card in cards
                            for user_id in card.mention_user_ids
                        ],
                        everyone=False,
                        roles=False,
                        replied_user=False,
                    ),
                )
                await self.sleep(self.spacing)
                return True
        finally:
            self._users[key] -= 1
            if not self._users[key]:
                del self._users[key]
                self._locks.pop(key, None)
