from contextlib import suppress
from datetime import UTC, datetime

import discord

from pequeno_principe.bot import card_theme
from pequeno_principe.bot.game_cards import game_card
from pequeno_principe.bot.game_publisher import Publication
from pequeno_principe.domain.cards import Card, CardAuthor
from pequeno_principe.domain.game_events import match_delivery_key, promotion_delivery_key
from pequeno_principe.domain.game_stats import Queue
from pequeno_principe.domain.tft_rarity import TftTierPolicy


def match_card(match, result, traits):
    labels = {
        Queue.RANKED_TFT: "Ranqueada",
        Queue.RANKED_TFT_DOUBLE_UP: "Duplas",
        Queue.RANKED_TFT_TURBO: "Hiperrenovação",
    }
    description = labels.get(match.queue, "Partida")
    if result.placement <= 4:
        description += " · Top 4"
    if match.duration:
        description += f" · {match.duration // 60}:{match.duration % 60:02d}"
    fields = []
    if result.level is not None:
        fields.append(card_theme.short_field("Nível", str(result.level)))
    if result.points_change is not None:
        fields.append(card_theme.short_field("PdL", f"{result.points_change:+}"))
    if traits:
        fields.append(("Principais traços", card_theme.truncate(" · ".join(traits), 1024), False))
    timestamp = None
    if match.ended_at_ms is not None:
        with suppress(ValueError, OverflowError, OSError):
            timestamp = datetime.fromtimestamp(match.ended_at_ms / 1000, UTC)
    return Card(
        f"{result.placement}º lugar · TFT",
        description,
        color=card_theme.TOP_FOUR if result.placement <= 4 else card_theme.NEUTRAL,
        fields=tuple(fields),
        footer=card_theme.standard_footer("TFT"),
        author=CardAuthor(result.link.name[:256] or "Jogador"),
        timestamp=timestamp,
    )


class TftPresenter:
    channel_key = "tft"
    matches_title = "♟️ Ranqueadas de TFT"

    def __init__(self, names, policy=None):
        self.names = names
        self.policy = policy or TftTierPolicy()

    def card(self, event, title, description):
        return game_card(self.policy, event, event.link.user_id, title, description)

    async def publications(self, batch, coins=None):
        coins = coins or {}
        for promotion in batch.promotions:
            rank = promotion.after
            division = getattr(rank, "division", None) or ""
            name = discord.utils.escape_markdown(promotion.link.name)[:100]
            title = "🌟 Promoção de destaque!" if promotion.highlighted else "🏆 Promoção!"
            prefix = promotion_delivery_key(promotion) + ":"
            amount = next(
                (
                    v
                    for (game, user, key), v in coins.items()
                    if game == "tft" and user == promotion.link.user_id and key.startswith(prefix)
                ),
                0,
            )
            reward = f" · +{amount} 🪙" if amount else ""
            description = f"**{name}** chegou a **{rank.tier.value} {division}**!{reward}"
            yield Publication(
                "achievements",
                (promotion_delivery_key(promotion),),
                title,
                description,
                cards=(self.card(promotion, title, description),),
            )
        for match in batch.matches:
            winners = [result for result in match.results if result.placement == 1]
            if winners:
                lines = [
                    await self.winner(
                        result, coins.get(("tft", result.link.user_id, f"win:{match.match_id}"), 0)
                    )
                    for result in winners
                ]
                yield Publication(
                    "achievements",
                    ("win:" + match_delivery_key(match),),
                    "🏆 Primeiro lugar!",
                    "\n\n".join(lines),
                    cards=tuple(
                        self.card(
                            result,
                            "🏆 Primeiro lugar!",
                            line
                            + (
                                f" · {result.first_streak} primeiros lugares seguidos"
                                if result.first_streak >= 2
                                else ""
                            ),
                        )
                        for result, line in zip(winners, lines, strict=True)
                    ),
                )
        for event in batch.tft_events:
            unit = discord.utils.escape_markdown(await self.names.resolve("unit", event.unit.name))[
                :100
            ]
            name = discord.utils.escape_markdown(event.link.name)[:100]
            title = "⭐ Unidade 3 estrelas!"
            match_id = discord.utils.escape_markdown(event.match_id)[:100]
            description = (
                f"**{name}** conseguiu **{unit}** de custo {event.cost} · partida {match_id}!"
            )
            yield Publication(
                "achievements",
                (f"tft-3star:{event.link.user_id}:{event.match_id}",),
                title,
                description,
                cards=(self.card(event, title, description),),
            )
        for match in batch.matches:
            cards = []
            for result in match.results:
                traits = []
                for trait in result.traits[:5]:
                    with suppress(Exception):
                        name = await self.names.resolve("trait", trait.name)
                        if name:
                            name = card_theme.truncate(discord.utils.escape_markdown(name), 100)
                            if name:
                                traits.append(f"{trait.units} {name}")
                cards.append(match_card(match, result, traits))
            yield Publication(
                self.channel_key,
                (match_delivery_key(match),),
                self.match_name(match),
                "",
                cards=tuple(cards),
                card_users=tuple(result.link.user_id for result in match.results),
            )

    def match_name(self, match):
        labels = {
            Queue.RANKED_TFT: "Ranqueada",
            Queue.RANKED_TFT_DOUBLE_UP: "Duplas",
            Queue.RANKED_TFT_TURBO: "Hiperrenovação",
        }
        return f"{labels.get(match.queue, 'Partida')} · {match.match_id}"[:256]

    def result_line(self, result):
        return f"{result.placement}º · {discord.utils.escape_markdown(result.link.name)[:100]}" + (
            f" · {result.points_change:+} PdL" if result.points_change is not None else ""
        )

    async def winner(self, result, amount=0):
        async def resolve(kind, items):
            names = []
            for item in items:
                with suppress(Exception):
                    name = await self.names.resolve(kind, item.name)
                    if name:
                        names.append(name)
            return names

        traits = await resolve("trait", result.traits[:5])
        units = await resolve("unit", result.three_star_units[:10])
        return (
            f"**{discord.utils.escape_markdown(result.link.name)[:100]}** · "
            f"nível {result.level or '?'}{f' · +{amount} 🪙' if amount else ''}\n"
            f"Composição: {', '.join(traits) or '—'}\n"
            f"3★: {', '.join(units) or '—'}"
        )
