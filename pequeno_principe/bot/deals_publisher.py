import json
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import urlsplit

import discord

from pequeno_principe.bot.achievement_cards import escape_text
from pequeno_principe.bot.card_theme import DEALS, standard_footer, truncate
from pequeno_principe.bot.message_sink import DiscordMessageSink
from pequeno_principe.bot.responses import embed
from pequeno_principe.domain.cards import Card
from pequeno_principe.domain.deals import STORE_URLS
from pequeno_principe.domain.images import https_url
from pequeno_principe.ports.messages import Delivery
from pequeno_principe.services.batch_publisher import BatchPublisher


def _money(value):
    return f"R$ {value // 100:,}".replace(",", ".") + f",{value % 100:02d}"


def _line(deal):
    name = escape_text(deal.name.replace("[", "").replace("]", ""), 300)
    url = deal.url.replace(")", "%29").replace("(", "%28")
    return (
        f"[{name}]({url}) · ~~{_money(deal.list_price)}~~ "
        f"**{_money(deal.price)}** · −{deal.discount}%"
    )


class DealsPresenter:
    def identity(self, item):
        platform, deals = item
        return json.dumps(
            [
                "deals",
                platform,
                sorted(d.product_id for d in deals),
                [(d.product_id, d.price, d.list_price, d.ends_at) for d in deals],
            ],
            ensure_ascii=False,
        )

    def header(self, batch, index):
        return None

    def card(self, item):
        platform, deals = item
        deals = sorted(deals, key=lambda deal: (-deal.discount, deal.name.casefold()))
        best = deals[0]
        description = (
            f"Maior desconto: {escape_text(best.name, 300)} "
            f"por {_money(best.price)} (−{best.discount}%)"
        )
        ends = [deal.ends_at for deal in deals if deal.ends_at]
        if ends:
            description += f"\nVálido até <t:{min(ends)}:R>"
        lines = []
        for index, deal in enumerate(deals):
            line = _line(deal)
            remaining = len(deals) - index - 1
            suffix = f"\n… e mais {remaining}" if remaining else ""
            candidate = description + "\n" + "\n".join([*lines, line]) + suffix
            if len(candidate) > 4096 or truncate(candidate, 4096) != candidate:
                break
            lines.append(line)
        remaining = len(deals) - len(lines)
        if remaining:
            lines.append(f"… e mais {remaining}")
        description += "\n" + "\n".join(lines)
        host = (
            "shared.akamai.steamstatic.com"
            if platform == "steam"
            else "store-images.s-microsoft.com"
        )
        covers = [
            d.cover_url
            for d in deals
            if https_url(d.cover_url)
            and urlsplit(d.cover_url).hostname == host
            and not urlsplit(d.cover_url).username
            and not urlsplit(d.cover_url).password
        ][:4]
        return Card(
            f"🏷️ Promoções da semana · {platform.title() if platform == 'steam' else 'Xbox'}",
            description,
            color=DEALS,
            hero_url=covers[0] if covers else None,
            extra_image_urls=tuple(covers[1:]),
            url=STORE_URLS[platform],
            footer=standard_footer("Promoções"),
            timestamp=datetime.now(UTC),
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
    def __init__(
        self, bot, channels, following, key="deals", *, sink=None, ledger=None, covers=None
    ):
        self.bot, self.channels, self.following, self.key = bot, channels, following, key
        self.batches = BatchPublisher(sink or DiscordMessageSink(bot, channels), ledger=ledger)
        self.covers = covers

    async def channel(self, guild_id):
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return None
        channel_id = await self.channels.get_channel(guild_id, self.key)
        return guild.get_channel(channel_id) if channel_id else None

    async def deal_guilds(self):
        return [guild.id for guild in self.bot.guilds if await self.channel(guild.id)]

    async def publish_deals(self, guild_id, sections):
        items = []
        for platform in ("steam", "xbox"):
            deals = sorted(sections.get(platform, ()), key=lambda deal: -deal.discount)
            if not deals:
                continue
            if platform == "xbox" and self.covers:
                try:
                    images = await self.covers.covers(
                        [d.product_id for d in deals[:4] if not d.cover_url]
                    )
                    deals = [
                        replace(d, cover_url=d.cover_url or images.get(d.product_id)) for d in deals
                    ]
                except Exception:
                    pass
            items.append((platform, deals))

        async def delivered(batch):
            pass

        success = bool(items)
        for item in items:
            result = await self.batches.publish(
                guild_id, self.key, [item], DealsPresenter(), delivered
            )
            success = success and result is Delivery.DONE
        return success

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
        description = "\n".join(lines)
        try:
            user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
            await user.send(
                embed=embed(
                    description,
                    title="🏷️ Jogos seguidos em promoção",
                    color=DEALS,
                    footer=standard_footer("Promoções") + " · " + footer,
                ),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.Forbidden:
            return True
        except discord.HTTPException:
            return False
        return True
