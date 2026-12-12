import discord

from pequeno_principe.bot.responses import embed
from pequeno_principe.domain.game_events import match_delivery_key, promotion_delivery_key


class DiscordGamePublisher:
    def __init__(self, bot, repository, names, *, game_label):
        self.bot, self.repository, self.names = bot, repository, names
        self.game_label = game_label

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
        matches_channel = await self.channel(guild_id, game)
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
                lines = []
                for result in winners:
                    traits = [await self.names.resolve("trait", t.name) for t in result.traits[:5]]
                    units = [
                        await self.names.resolve("unit", u.name)
                        for u in result.three_star_units[:10]
                    ]
                    lines.append(
                        f"**{discord.utils.escape_markdown(result.link.name)[:100]}** · "
                        f"nível {result.level or '?'}\n"
                        f"Composição: {', '.join(traits) or '—'}\n"
                        f"3★: {', '.join(units) or '—'}"
                    )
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
                    message = embed("", title=f"♟️ Ranqueadas de {self.game_label}")
                    for name, value in fields:
                        message.add_field(name=name, value=value, inline=False)
                    await self.send(matches_channel, guild_id, game, keys, message)
                    fields.clear()
                    keys.clear()

            for match in batch.matches:
                key = match_delivery_key(match)
                if await self.repository.was_delivered(guild_id, game, key):
                    continue
                lines = [
                    f"{r.placement}º · {discord.utils.escape_markdown(r.link.name)[:100]}"
                    + (f" · {r.points_change:+} PdL" if r.points_change is not None else "")
                    for r in match.results
                ]
                value = "\n".join(lines)[:1024] or "Sem resultados"
                name = f"Partida {match.match_id}"[:256]
                if fields and (
                    len(fields) >= 20
                    or sum(len(n) + len(v) for n, v in fields) + len(name) + len(value) > 5500
                ):
                    await flush()
                fields.append((name, value))
                keys.append(key)
            await flush()
