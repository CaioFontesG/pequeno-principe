import discord

from pequeno_principe.bot.responses import embed
from pequeno_principe.domain.game_events import match_delivery_key, promotion_delivery_key


class DiscordGamePublisher:
    def __init__(self, bot, repository, presenter):
        self.bot, self.repository, self.presenter = bot, repository, presenter

    async def channel(self, guild_id, key):
        guild = self.bot.get_guild(guild_id)
        channel_id = await self.repository.get_channel(guild_id, key)
        return guild.get_channel(channel_id) if guild and channel_id else None

    async def send(self, channel, guild_id, game, keys, message):
        await channel.send(embed=message, allowed_mentions=discord.AllowedMentions.none())
        for key in keys:
            await self.repository.mark_delivered(guild_id, game, key)

    async def publish(self, guild_id, game, batch):
        achievements = await self.channel(guild_id, "achievements")
        matches_channel = await self.channel(guild_id, self.presenter.channel_key)
        if achievements:
            for promotion in batch.promotions:
                key = promotion_delivery_key(promotion)
                if await self.repository.was_delivered(guild_id, game, key):
                    continue
                rank = promotion.after
                division = getattr(rank, "division", None) or ""
                name = discord.utils.escape_markdown(promotion.link.name)[:100]
                title = "🌟 Promoção de destaque!" if promotion.highlighted else "🏆 Promoção!"
                await self.send(
                    achievements,
                    guild_id,
                    game,
                    [key],
                    embed(f"**{name}** chegou a **{rank.tier.value} {division}**!", title=title),
                )
            for match in batch.matches:
                winners = [result for result in match.results if result.placement == 1]
                key = "win:" + match_delivery_key(match)
                if not winners or await self.repository.was_delivered(guild_id, game, key):
                    continue
                lines = [await self.presenter.winner(result) for result in winners]
                await self.send(
                    achievements,
                    guild_id,
                    game,
                    [key],
                    embed("\n\n".join(lines)[:4000], title="🏆 Primeiro lugar!"),
                )
        if matches_channel:
            fields, keys = [], []

            async def flush():
                if fields:
                    message = embed("", title=self.presenter.matches_title)
                    for name, value in fields:
                        message.add_field(name=name, value=value, inline=False)
                    await self.send(matches_channel, guild_id, game, keys, message)
                    fields.clear()
                    keys.clear()

            for match in batch.matches:
                key = match_delivery_key(match)
                if await self.repository.was_delivered(guild_id, game, key):
                    continue
                lines = [self.presenter.result_line(result) for result in match.results]
                value = "\n".join(lines)[:1024] or "Sem resultados"
                name = self.presenter.match_name(match)
                if fields and (
                    len(fields) >= 20
                    or sum(len(n) + len(v) for n, v in fields) + len(name) + len(value) > 5500
                ):
                    await flush()
                fields.append((name, value))
                keys.append(key)
            await flush()
