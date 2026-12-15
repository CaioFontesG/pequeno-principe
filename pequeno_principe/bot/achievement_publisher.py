import logging

import discord

from pequeno_principe.bot.achievement_cards import AchievementCardPresenter
from pequeno_principe.bot.message_sink import ChannelWarnings, DiscordMessageSink, resolve_channel
from pequeno_principe.bot.responses import embed
from pequeno_principe.ports.messages import Delivery
from pequeno_principe.services.batch_publisher import BatchPublisher

logger = logging.getLogger(__name__)


def _safe(value, limit=300):
    return discord.utils.escape_markdown(str(value or ""))[:limit]


class DiscordAchievementPublisher:
    def __init__(self, bot, channels, presenter, sink=None, ledger=None):
        self.bot, self.channels, self.presenter = bot, channels, presenter
        self.batches = BatchPublisher(
            sink if sink is not None else DiscordMessageSink(bot, channels), ledger=ledger
        )
        self.warnings = getattr(self.batches.sink, "warnings", None) or ChannelWarnings()

    async def channel(self, guild_id, key):
        return await resolve_channel(self.bot, self.channels, guild_id, key)

    def player(self, guild, user_id):
        member = guild.get_member(user_id)
        return _safe(member.display_name) if member else f"<@{user_id}>"

    async def send(self, channel, title, lines):
        # Description limit is 4096; individual lines are bounded before batching.
        chunks, current = [], ""
        for line in lines:
            while line:
                available = 4000 - len(current) - bool(current)
                if not available:
                    chunks.append(current)
                    current = ""
                    continue
                part, line = line[:available], line[available:]
                current += ("\n" if current else "") + part
                if line:
                    chunks.append(current)
                    current = ""
        if current or not chunks:
            chunks.append(current)
        for chunk in chunks:
            await channel.send(
                embed=embed(chunk, title=title[:256]),
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def publish_session(self, session, coins=None, delivered=None):
        guild = self.bot.get_guild(session.player.guild_id)
        author = (
            self.player(guild, session.player.user_id) if guild else f"<@{session.player.user_id}>"
        )
        presenter = AchievementCardPresenter(self.presenter, author, session.title_name, coins)
        if delivered is None:

            async def delivered(batch):
                pass

        return await self.batches.publish(
            session.player.guild_id, "achievements", session.events, presenter, delivered
        )

    async def publish_milestone(self, event, coins=None):
        guild_id = event.player.guild_id
        if not await self.channels.get_channel(guild_id, "achievements"):
            return Delivery.NOT_CONFIGURED
        channel = await self.channel(event.player.guild_id, "achievements")
        if not channel:
            self.warnings.warn(guild_id, "achievements")
            return Delivery.PENDING
        guild = self.bot.get_guild(event.player.guild_id)
        amount = (coins or {}).get((event.player.platform, event.player.user_id, event.key), 0)
        reward = f" · +{amount} 🪙" if amount else ""
        try:
            await self.send(
                channel,
                f"🏆 Marco {self.presenter.label}",
                [
                    f"{self.player(guild, event.player.user_id)} alcançou "
                    f"**{event.value} {self.presenter.unit}**!{reward}"
                ],
            )
        except discord.Forbidden, discord.NotFound:
            self.warnings.warn(guild_id, "achievements")
            return Delivery.PENDING
        return Delivery.DONE

    async def publish_invite(self, invite):
        channel = await self.channel(invite.guild_id, "achievements")
        if not channel:
            return False
        guild = self.bot.get_guild(invite.guild_id)
        players = ", ".join(self.player(guild, user) for user in invite.user_ids)
        await self.send(channel, "🎮 Bora jogar!", [f"**{_safe(invite.title_name)}**: {players}"])
        return True

    async def game_pass_guilds(self):
        result = []
        for guild in self.bot.guilds:
            try:
                if await self.channels.get_channel(guild.id, "xbox"):
                    result.append(guild.id)
            except Exception as exc:
                logger.warning("%s", type(exc).__name__)
        return result

    async def publish_game_pass(self, guild_id, games):
        channel = await self.channel(guild_id, "xbox")
        if not channel:
            return False
        await self.send(
            channel,
            "🎮 Novidades no Game Pass",
            [f"• {_safe(game.name)}" for game in games],
        )
        return True
