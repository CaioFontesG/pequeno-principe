import logging

import discord

from pequeno_principe.bot.responses import embed
from pequeno_principe.domain.achievements import AchievementKind, Rarity

logger = logging.getLogger(__name__)


def _safe(value, limit=300):
    return discord.utils.escape_markdown(str(value or ""))[:limit]


class DiscordAchievementPublisher:
    def __init__(self, bot, channels, presenter):
        self.bot, self.channels, self.presenter = bot, channels, presenter

    async def channel(self, guild_id, key):
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return None
        channel_id = await self.channels.get_channel(guild_id, key)
        return guild.get_channel(channel_id) if channel_id else None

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

    async def publish_session(self, session, coins=None):
        channel = await self.channel(session.player.guild_id, "achievements")
        if not channel:
            return False
        guild = self.bot.get_guild(session.player.guild_id)
        lines = [
            f"**{self.player(guild, session.player.user_id)}** · **{_safe(session.title_name)}**"
        ]
        for event in session.events:
            amount = (coins or {}).get((event.player.platform, event.player.user_id, event.key), 0)
            reward = f" · +{amount} 🪙" if amount else ""
            if event.kind == AchievementKind.COMPLETION:
                lines.append("🏆 100% concluído!" + reward)
                continue
            rarity = {Rarity.LEGENDARY: "💎 lendária", Rarity.RARE: "✨ rara"}.get(event.rarity, "")
            if event.rarity_percentage is not None:
                rarity += (
                    f" ({event.rarity_percentage:g}%)"
                    if rarity
                    else f"{event.rarity_percentage:g}%"
                )
            points = f" · {event.points} {self.presenter.unit}" if event.points is not None else ""
            lines.append(
                f"• {_safe(event.name)}{points}" + (f" · {rarity}" if rarity else "") + reward
            )
        await self.send(channel, f"{self.presenter.emoji} Conquistas {self.presenter.label}", lines)
        return True

    async def publish_milestone(self, event, coins=None):
        channel = await self.channel(event.player.guild_id, "achievements")
        if not channel:
            return False
        guild = self.bot.get_guild(event.player.guild_id)
        amount = (coins or {}).get((event.player.platform, event.player.user_id, event.key), 0)
        reward = f" · +{amount} 🪙" if amount else ""
        await self.send(
            channel,
            f"🏆 Marco {self.presenter.label}",
            [
                f"{self.player(guild, event.player.user_id)} alcançou "
                f"**{event.value} {self.presenter.unit}**!{reward}"
            ],
        )
        return True

    async def publish_invite(self, invite):
        channel = await self.channel(invite.guild_id, "achievements")
        if not channel:
            return False
        guild = self.bot.get_guild(invite.guild_id)
        players = ", ".join(self.player(guild, user) for user in invite.user_ids)
        await self.send(channel, "🎮 Bora jogar!", [f"**{_safe(invite.title_name)}**: {players}"])
        return True

    async def publish_game_pass(self, games):
        sent = False
        failure = None
        for guild in self.bot.guilds:
            try:
                channel = await self.channel(guild.id, "xbox")
                if channel:
                    await self.send(
                        channel,
                        "🎮 Novidades no Game Pass",
                        [f"• {_safe(game.name)}" for game in games],
                    )
                    sent = True
            except Exception as exc:
                logger.warning("%s", type(exc).__name__)
                failure = exc
        if not sent and failure is not None:
            raise failure
        return sent
