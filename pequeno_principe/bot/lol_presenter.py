import hashlib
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
from pequeno_principe.domain.lol_queues import queue_name
from pequeno_principe.domain.lol_rarity import LolTierPolicy
from pequeno_principe.ports.tier_policy import TierPolicy
from pequeno_principe.services.lol_assets import champion_images, champion_images_by_id


def safe(value):
    return card_theme.truncate(discord.utils.escape_markdown(str(value)), 100)


def match_card(match, result, champion, author, image_url=None):
    p = result.participant
    outcome = "Vitória" if p.win else "Derrota"
    queue = queue_name(match.queue_id, match.game_mode)
    if queue == "Partida":
        queue = "Solo/Duo" if match.queue == Queue.RANKED_SOLO_5x5 else "Flex"
    description = safe(queue)
    if p.duration > 0:
        description += f" · {p.duration // 60}:{p.duration % 60:02d}"
    fields = [
        ("KDA", f"{p.kills} / {p.deaths} / {p.assists}", True),
        ("CS/min", f"{result.cs_per_minute:.1f}".replace(".", ","), True),
        ("Dano a campeões", f"{p.damage:,}".replace(",", "."), True),
        ("Visão", str(p.vision_score), True),
    ]
    if result.points_change is not None:
        fields.append(("PdL", f"{result.points_change:+}", True))
    if len(match.results) > 1 and match.group_mvp == result:
        fields.append(("MVP do grupo", safe(author.name) or "Jogador", False))
    timestamp = None
    if match.ended_at_ms is not None:
        with suppress(ValueError, OverflowError, OSError):
            timestamp = datetime.fromtimestamp(match.ended_at_ms / 1000, UTC)
    return Card(
        f"{outcome} · {safe(champion) or 'Campeão'}",
        description,
        image_url=image_url,
        color=card_theme.VICTORY if p.win else card_theme.DEFEAT,
        fields=tuple(fields),
        footer=card_theme.standard_footer("LoL"),
        author=author,
        timestamp=timestamp,
    )


class LolPresenter:
    channel_key = "lol"
    matches_title = "⚔️ Partidas de LoL"

    def __init__(self, names, policy: TierPolicy | None = None, *, assets=None, rank_emblems=None):
        self.names = names
        self.policy = policy if policy is not None else LolTierPolicy()
        self.assets = assets
        self.rank_emblems = rank_emblems

    def card(self, event, user_id, title, description):
        return game_card(self.policy, event, user_id, title, description)

    async def publications(self, batch, coins=None):
        coins = coins or {}
        for promotion in batch.promotions:
            prefix = promotion_delivery_key(promotion) + ":"
            amount = next(
                (
                    v
                    for (game, user, key), v in coins.items()
                    if game == "lol" and user == promotion.link.user_id and key.startswith(prefix)
                ),
                0,
            )
            card = promotion_card(self.policy, promotion, "lol", amount, self.rank_emblems)
            yield Publication(
                "achievements",
                (promotion_delivery_key(promotion),),
                card.title,
                card.description,
                cards=(card,),
                author_users=(promotion.link.user_id,),
            )
        event_images = await champion_images_by_id(
            (event.champion_id for event in batch.lol_events), self.assets
        )
        for event in batch.lol_events:
            key = f"lol-event:{event.link.user_id}:{event.match_id}:{event.kind}"
            name = safe(event.link.name)
            if event.kind in ("pentakill", "quadrakill"):
                label = "Pentakill" if event.kind == "pentakill" else "Quadrakill"
                amount = (
                    coins.get(("lol", event.link.user_id, f"penta:{event.match_id}"), 0)
                    if event.kind == "pentakill"
                    else 0
                )
                champion = None
                if event.champion_id and self.names is not None:
                    with suppress(Exception):
                        champion = await self.names.resolve("champion", str(event.champion_id))
                champion = safe(champion) if champion else ""
                queue = safe(queue_name(event.queue_id, event.game_mode))
                title = f"{label} · {champion}" if champion else label
                description = f"{name} fez {event.value} {label.lower()} em {queue}."
                fields = [("Fila", queue, True)]
                if event.duration and event.duration > 0:
                    fields.append(
                        ("Duração", f"{event.duration // 60}:{event.duration % 60:02d}", True)
                    )
                if amount:
                    fields.append(("Recompensa", f"+{amount} moedas", True))
                timestamp = None
                if event.ended_at_ms is not None:
                    with suppress(ValueError, OverflowError, OSError):
                        timestamp = datetime.fromtimestamp(event.ended_at_ms / 1000, UTC)
                card = replace(
                    self.card(event, event.link.user_id, title, description),
                    image_url=event_images.get(str(event.champion_id)),
                    fields=tuple(fields),
                    author=CardAuthor(event.link.name[:256] or "Jogador"),
                    footer=card_theme.standard_footer("LoL"),
                    timestamp=timestamp,
                )
                yield Publication(
                    "achievements",
                    (key,),
                    title,
                    description,
                    cards=(card,),
                    author_users=(event.link.user_id,),
                )
            elif event.kind in ("zero_kills", "loss_streak"):
                if event.kind == "zero_kills":
                    title = "😅 Dia difícil"
                    description = f"{name} terminou a partida sem abates. A próxima é sua!"
                    fields = (
                        card_theme.short_field("Abates", "0"),
                        card_theme.short_field("Mortes", str(event.value)),
                    )
                else:
                    title = "😅 Maré de azar"
                    description = f"A virada vem aí, {name}!"
                    fields = (card_theme.short_field("Derrotas seguidas", str(event.value)),)
                timestamp = None
                if event.ended_at_ms is not None:
                    with suppress(ValueError, OverflowError, OSError):
                        timestamp = datetime.fromtimestamp(event.ended_at_ms / 1000, UTC)
                card = Card(
                    title,
                    description,
                    color=card_theme.NEUTRAL,
                    fields=fields,
                    author=CardAuthor(event.link.name[:256] or "Jogador"),
                    footer=card_theme.standard_footer("LoL"),
                    timestamp=timestamp,
                )
                yield Publication(
                    "lol",
                    (key,),
                    title,
                    description,
                    cards=(card,),
                    author_users=(event.link.user_id,),
                )
        for link, achievements in batch.achievements:
            # Each chunk has a deterministic key and fits a Discord embed.
            ordered = sorted(achievements, key=lambda a: (a.id, a.level, a.title or ""))
            for start in range(0, len(ordered), 10):
                chunk = ordered[start : start + 10]
                identity = repr([(a.id, a.level, a.title) for a in chunk]).encode()
                key = f"challenges:{link.user_id}:" + hashlib.sha256(identity).hexdigest()
                cards = []
                for a in chunk:
                    fields = []
                    if a.rarity_percentage is not None:
                        percentage = f"{a.rarity_percentage:g}".replace(".", ",")
                        fields.append(
                            card_theme.short_field("Raridade", f"{percentage}% dos jogadores")
                        )
                    if a.title:
                        fields.append(card_theme.short_field("Título liberado", safe(a.title)))
                    amount = coins.get(("lol", link.user_id, f"challenge:{a.id}:{a.level}"), 0)
                    if amount:
                        fields.append(card_theme.short_field("Recompensa", f"+{amount} moedas"))
                    title = f"Desafio conquistado · {safe(a.name)}"
                    description = f"{safe(link.name)} alcançou {safe(a.level)}."
                    cards.append(
                        replace(
                            self.card(a, link.user_id, title, description),
                            fields=tuple(fields),
                            author=CardAuthor(link.name[:256] or "Jogador"),
                            footer=card_theme.standard_footer("LoL"),
                        )
                    )
                yield Publication(
                    "achievements",
                    (key,),
                    "🏅 Desafios conquistados",
                    "",
                    cards=tuple(cards),
                    author_users=(link.user_id,) * len(cards),
                )
        mastery_images = await champion_images_by_id(
            (mastery.champion for _, masteries in batch.masteries for mastery in masteries),
            self.assets,
        )
        for link, masteries in batch.masteries:
            for mastery in masteries:
                champion = None
                if self.names is not None and mastery.champion:
                    with suppress(Exception):
                        champion = await self.names.resolve("champion", str(mastery.champion))
                champion = safe(champion) if champion else "Campeão"
                key = f"mastery:{link.user_id}:{mastery.champion}:{mastery.level}"
                title = f"Maestria {mastery.level} · {champion}"
                description = f"{safe(link.name)} alcançou um novo patamar de maestria."
                fields = (
                    (
                        card_theme.short_field(
                            "Pontos de maestria", f"{mastery.points:,}".replace(",", ".")
                        ),
                    )
                    if mastery.points is not None
                    else ()
                )
                card = Card(
                    title,
                    description,
                    image_url=mastery_images.get(str(mastery.champion)),
                    fields=fields,
                    author=CardAuthor(link.name[:256] or "Jogador"),
                    footer=card_theme.standard_footer("LoL"),
                )
                yield Publication(
                    "achievements",
                    (key,),
                    title,
                    description,
                    cards=(card,),
                    author_users=(link.user_id,),
                )
        images = await champion_images(batch.matches, self.assets)
        for match in batch.matches:
            cards = []
            for result in match.results:
                champion = await self.names.resolve("champion", str(result.participant.champion))
                cards.append(
                    match_card(
                        match,
                        result,
                        champion,
                        CardAuthor(result.link.name[:256] or "Jogador"),
                        images.get(str(result.participant.champion)),
                    )
                )
            yield Publication(
                "lol",
                (match_delivery_key(match),),
                f"Partida · {safe(match.match_id)}",
                "",
                cards=tuple(cards),
                card_users=tuple(result.link.user_id for result in match.results),
            )
