import discord

from pequeno_principe.bot.game_publisher import Publication
from pequeno_principe.domain.game_events import match_delivery_key, promotion_delivery_key
from pequeno_principe.domain.game_stats import Queue


class TftPresenter:
    channel_key = "tft"
    matches_title = "♟️ Ranqueadas de TFT"

    def __init__(self, names):
        self.names = names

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
            yield Publication(
                "achievements",
                (promotion_delivery_key(promotion),),
                title,
                f"**{name}** chegou a **{rank.tier.value} {division}**!{reward}",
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
