import asyncio
import logging
import re
import time
from collections import OrderedDict
from datetime import timedelta

import discord

from pequeno_principe.bot.card_theme import encode_nonce
from pequeno_principe.bot.responses import render_card_group
from pequeno_principe.domain.cards import validate_cards
from pequeno_principe.ports.messages import SendResult, SendStatus

log = logging.getLogger(__name__)


def decode_nonce(footer):
    match = re.search(r"#([0-9a-f]{6})$", footer or "")
    return match.group(1) if match else None


class ChannelWarnings:
    def __init__(self, clock=time.monotonic):
        self.clock, self.seen = clock, OrderedDict()

    def warn(self, guild_id, channel_key):
        key, now = (guild_id, channel_key), self.clock()
        if key in self.seen and now - self.seen[key] < 21600:
            return
        self.seen.pop(key, None)
        self.seen[key] = now
        if len(self.seen) > 128:
            self.seen.popitem(last=False)
        log.warning("Canal %s indisponível no servidor %s", channel_key, guild_id)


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
        self.warnings = ChannelWarnings()

    async def send(self, guild_id, channel_key, header, cards, nonce=None):
        validate_cards(cards, nonce=bool(nonce))
        key = (guild_id, channel_key)
        lock = self._locks.setdefault(key, asyncio.Lock())
        self._users[key] = self._users.get(key, 0) + 1
        try:
            async with lock:
                channel_id = await self.channels.get_channel(guild_id, channel_key)
                if not channel_id:
                    return SendResult(SendStatus.NOT_CONFIGURED)
                guild = self.bot.get_guild(guild_id)
                channel = guild.get_channel(channel_id) if guild else None
                if channel is None:
                    self.warnings.warn(guild_id, channel_key)
                    return SendResult(SendStatus.UNAVAILABLE)
                embeds = []
                for index, card in enumerate(cards):
                    group = render_card_group(card)
                    if nonce and index == len(cards) - 1:
                        footer = group[0].footer.text
                        if len(group) > 1:
                            group[-1].set_footer(text=encode_nonce("", nonce))
                        else:
                            group[-1].set_footer(text=encode_nonce(footer, nonce))
                    embeds.extend(group)
                options = {"nonce": nonce} if nonce is not None else {}
                try:
                    message = await channel.send(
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
                        **options,
                    )
                except discord.HTTPException:
                    self.warnings.warn(guild_id, channel_key)
                    return SendResult(SendStatus.UNAVAILABLE)
                await self.sleep(self.spacing)
                return SendResult(SendStatus.SENT, message.id)
        finally:
            self._users[key] -= 1
            if not self._users[key]:
                del self._users[key]
                self._locks.pop(key, None)

    async def find(self, guild_id, channel_key, nonce, since):
        channel = await resolve_channel(self.bot, self.channels, guild_id, channel_key)
        if channel is None:
            if await self.channels.get_channel(guild_id, channel_key):
                self.warnings.warn(guild_id, channel_key)
            return None
        try:
            after = since - timedelta(minutes=1)
            for _ in range(6):
                count = 0
                async for message in channel.history(limit=50, after=after):
                    count += 1
                    after = message
                    if self.bot.user is None or message.author != self.bot.user:
                        continue
                    for item in message.embeds:
                        if decode_nonce(item.footer.text) == nonce[:6]:
                            return message.id
                if count < 50:
                    break
        except discord.HTTPException:
            self.warnings.warn(guild_id, channel_key)
        return None
