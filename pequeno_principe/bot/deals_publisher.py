import discord

from pequeno_principe.bot.responses import embed


def _money(value):
    return f"R$ {value // 100:,}".replace(",", ".") + f",{value % 100:02d}"


def _line(deal):
    name = discord.utils.escape_markdown(deal.name.replace("[", "").replace("]", "")[:300])
    url = deal.url.replace(")", "%29").replace("(", "%28")
    ending = f" · até <t:{deal.ends_at}:d>" if deal.ends_at else ""
    return (
        f"• [{name}]({url}) — ~~{_money(deal.list_price)}~~ "
        f"**{_money(deal.price)}** (-{deal.discount}%){ending}"
    )


def _chunks(sections, limit=4000):
    chunks, current = [], ""
    for platform in ("steam", "xbox"):
        lines = [_line(deal) for deal in sections.get(platform, [])]
        lines = [line for line in lines if len(line) <= limit - 12]
        if not lines:
            continue
        heading = f"**{platform.title()}**"
        for index, line in enumerate(lines):
            prefix = f"{heading}\n" if not current or len(current) + len(line) + 1 > limit else ""
            if prefix and current:
                chunks.append(current)
                current = ""
            elif current and index == 0:
                prefix = f"\n{heading}\n"
            addition = prefix + line if prefix else "\n" + line
            if len(current) + len(addition) > limit:
                chunks.append(current)
                current = f"{heading}\n{line}"
            else:
                current += addition
    if current:
        chunks.append(current)
    return chunks


class DiscordDealsPublisher:
    def __init__(self, bot, channels, following, key="deals"):
        self.bot, self.channels, self.following, self.key = bot, channels, following, key

    async def channel(self, guild_id):
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return None
        channel_id = await self.channels.get_channel(guild_id, self.key)
        return guild.get_channel(channel_id) if channel_id else None

    async def deal_guilds(self):
        return [guild.id for guild in self.bot.guilds if await self.channel(guild.id)]

    async def publish_deals(self, guild_id, sections):
        channel = await self.channel(guild_id)
        if not channel:
            return False
        sent = False
        try:
            for chunk in _chunks(sections):
                await channel.send(
                    embed=embed(chunk, title="🏷️ Promoções da semana"),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                sent = True
        except discord.HTTPException:
            return sent
        return sent

    async def alert_user(self, user_id, items):
        valid = set()
        for guild_id in dict.fromkeys(guild for guild, _ in items):
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue
            if guild.get_member(user_id) is None:
                try:
                    await guild.fetch_member(user_id)
                except discord.NotFound:
                    await self.following.remove_member_follows(guild_id, user_id)
                    continue
                except discord.HTTPException:
                    return False
            valid.add(guild_id)
        deals = {}
        for guild_id, deal in items:
            if guild_id in valid:
                deals.setdefault((deal.platform, deal.product_id), deal)
        if not deals:
            return True
        footer = "Para parar, use /jogo promocoes avisar:False no servidor."
        ordered = sorted(deals.values(), key=lambda deal: deal.discount, reverse=True)
        lines = []
        for deal in ordered:
            line = _line(deal)
            remaining = len(ordered) - len(lines) - 1
            suffix = f"\n… e mais {remaining} promoções." if remaining else ""
            description = "\n".join([*lines, line]) + suffix + "\n\n" + footer
            if len(description) > 3700:
                break
            lines.append(line)
        remaining = len(ordered) - len(lines)
        if remaining:
            lines.append(f"… e mais {remaining} promoções.")
        description = "\n".join(lines) + "\n\n" + footer
        try:
            user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
            await user.send(
                embed=embed(description, title="🏷️ Jogos seguidos em promoção"),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.Forbidden:
            return True
        except discord.HTTPException:
            return False
        return True
