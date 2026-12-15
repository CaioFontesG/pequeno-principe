import discord

from pequeno_principe.bot.achievement_cards import STYLES
from pequeno_principe.bot.game_publisher import Publication
from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.cards import Card
from pequeno_principe.domain.game_events import match_delivery_key, promotion_delivery_key
from pequeno_principe.domain.game_stats import Queue
from pequeno_principe.domain.tft_rarity import TftTierPolicy


class TftPresenter:
    channel_key = "tft"
    matches_title = "♟️ Ranqueadas de TFT"

    def __init__(self, names, policy=None):
        self.names = names
        self.policy = policy or TftTierPolicy()

    def card(self, event, title, description):
        rarity = self.policy.rarity(event)
        style = STYLES[rarity]
        user = event.link.user_id
        return Card(
            title[:256],
            description[:4096],
            color=style.color,
            standalone=style.standalone,
            content=f"<@{user}> conquistou um destaque lendário!"
            if rarity == Rarity.LEGENDARY
            else None,
            mention_user_ids=(user,) if rarity == Rarity.LEGENDARY else (),
        )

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
            lines = [self.result_line(result) for result in match.results]
            yield Publication(
                self.channel_key,
                (match_delivery_key(match),),
                self.match_name(match),
                "\n".join(lines),
                True,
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
        traits = [await self.names.resolve("trait", t.name) for t in result.traits[:5]]
        units = [await self.names.resolve("unit", u.name) for u in result.three_star_units[:10]]
        return (
            f"**{discord.utils.escape_markdown(result.link.name)[:100]}** · "
            f"nível {result.level or '?'}{f' · +{amount} 🪙' if amount else ''}\n"
            f"Composição: {', '.join(traits) or '—'}\n"
            f"3★: {', '.join(units) or '—'}"
        )
