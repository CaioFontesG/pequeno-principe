from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime

import discord

from pequeno_principe.bot import card_theme
from pequeno_principe.bot.game_cards import game_card
from pequeno_principe.bot.game_publisher import Publication
from pequeno_principe.bot.promotion_cards import promotion_card
from pequeno_principe.domain.cards import Card, CardAuthor
from pequeno_principe.domain.game_events import match_delivery_key, promotion_delivery_key
from pequeno_principe.domain.game_stats import Queue
from pequeno_principe.domain.tft_rarity import TftTierPolicy
from pequeno_principe.services.lol_assets import images_by_id


def match_card(match, result, traits):
    labels = {
        Queue.RANKED_TFT: "Ranqueada",
        Queue.RANKED_TFT_DOUBLE_UP: "Duplas",
        Queue.RANKED_TFT_TURBO: "Hiperrenovação",
    }
    description = labels.get(match.queue, "Partida")
    placement = (
        (result.placement + 1) // 2
        if match.queue == Queue.RANKED_TFT_DOUBLE_UP
        else result.placement
    )
    top = placement <= (2 if match.queue == Queue.RANKED_TFT_DOUBLE_UP else 4)
    if top:
        description += " · Top 2" if match.queue == Queue.RANKED_TFT_DOUBLE_UP else " · Top 4"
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
        f"{placement}º lugar · TFT",
        description,
        color=card_theme.TOP_FOUR if top else card_theme.NEUTRAL,
        fields=tuple(fields),
        footer=card_theme.standard_footer("TFT"),
        author=CardAuthor(result.link.name[:256] or "Jogador"),
        timestamp=timestamp,
    )


class TftPresenter:
    channel_key = "tft"
    matches_title = "♟️ Ranqueadas de TFT"

    def __init__(self, names, policy=None, *, assets=None, rank_emblems=None):
        self.names = names
        self.policy = policy or TftTierPolicy()
        self.assets = assets
        self.rank_emblems = rank_emblems

    def card(self, event, title, description):
        return game_card(self.policy, event, event.link.user_id, title, description)

    async def publications(self, batch, coins=None):
        coins = coins or {}
        identifiers = [event.unit.api_name for event in batch.tft_events]
        identifiers.extend(
            unit.api_name
            for match in batch.matches
            for result in match.results
            if result.placement == 1
            for unit in result.three_star_units[:10]
        )
        images = await images_by_id(identifiers, self.assets, "tft_unit")
        for promotion in batch.promotions:
            prefix = promotion_delivery_key(promotion) + ":"
            amount = next(
                (
                    v
                    for (game, user, key), v in coins.items()
                    if game == "tft" and user == promotion.link.user_id and key.startswith(prefix)
                ),
                0,
            )
            card = promotion_card(self.policy, promotion, "tft", amount, self.rank_emblems)
            yield Publication(
                "achievements",
                (promotion_delivery_key(promotion),),
                card.title,
                card.description,
                cards=(card,),
                author_users=(promotion.link.user_id,),
            )
        for match in batch.matches:
            winners = [result for result in match.results if result.placement == 1]
            if winners:
                cards = [
                    await self.winner_card(
                        match,
                        result,
                        coins.get(("tft", result.link.user_id, f"win:{match.match_id}"), 0),
                        images,
                    )
                    for result in winners
                ]
                yield Publication(
                    "achievements",
                    ("win:" + match_delivery_key(match),),
                    "🏆 Primeiro lugar!",
                    "",
                    cards=tuple(cards),
                    card_users=tuple(result.link.user_id for result in winners),
                )
        for event in batch.tft_events:
            unit = await self.safe_name("unit", event.unit.name)
            name = discord.utils.escape_markdown(event.link.name)[:100]
            title = f"{unit or 'Unidade'} chegou a 3 estrelas"
            description = f"{name or 'Jogador'} completou uma unidade de custo {event.cost}."
            card = replace(
                self.card(event, title, description),
                image_url=images.get(event.unit.api_name),
                fields=(("Custo da unidade", str(event.cost), True), ("Estrelas", "★★★", True)),
                author=CardAuthor(event.link.name[:256] or "Jogador"),
                footer=card_theme.standard_footer("TFT"),
                timestamp=next(
                    (match_timestamp(m) for m in batch.matches if m.match_id == event.match_id),
                    None,
                ),
            )
            yield Publication(
                "achievements",
                (f"tft-3star:{event.link.user_id}:{event.match_id}",),
                title,
                description,
                cards=(card,),
                author_users=(event.link.user_id,),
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

    async def safe_name(self, kind, identifier):
        with suppress(Exception):
            name = await self.names.resolve(kind, identifier)
            if name:
                return card_theme.truncate(discord.utils.escape_markdown(name), 100)
        return ""

    async def winner_card(self, match, result, amount, images):
        traits = []
        for trait in result.traits[:5]:
            name = await self.safe_name("trait", trait.name)
            if name:
                traits.append(f"{trait.units} {name}")
        units = []
        for unit in result.three_star_units[:10]:
            name = await self.safe_name("unit", unit.name)
            if name:
                units.append(name)
        name = card_theme.truncate(discord.utils.escape_markdown(result.link.name), 100)
        description = f"{name or 'Jogador'} venceu"
        description += f" com {', '.join(traits)}." if traits else "."
        fields = []
        if result.level is not None:
            fields.append(("Nível", str(result.level), True))
        if units:
            fields.append(("Unidades 3★", card_theme.truncate(", ".join(units), 1024), True))
        if result.first_streak >= 2:
            fields.append(("Sequência", f"{result.first_streak} primeiros lugares", True))
        if amount:
            fields.append(("Recompensa", f"+{amount} moedas", True))
        image = next(
            (images[u.api_name] for u in result.three_star_units[:10] if u.api_name in images), None
        )
        return replace(
            self.card(result, "1º lugar · TFT", description),
            image_url=image,
            fields=tuple(fields),
            author=CardAuthor(result.link.name[:256] or "Jogador"),
            footer=card_theme.standard_footer("TFT"),
            timestamp=match_timestamp(match),
        )


def match_timestamp(match):
    if match.ended_at_ms is not None:
        with suppress(ValueError, OverflowError, OSError):
            return datetime.fromtimestamp(match.ended_at_ms / 1000, UTC)
    return None
