import hashlib
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime

import discord

from pequeno_principe.bot import card_theme
from pequeno_principe.bot.game_cards import game_card
from pequeno_principe.bot.game_publisher import Publication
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

    def __init__(self, names, policy: TierPolicy | None = None, *, assets=None):
        self.names = names
        self.policy = policy if policy is not None else LolTierPolicy()
        self.assets = assets

    def card(self, event, user_id, title, description):
        return game_card(self.policy, event, user_id, title, description)

    async def publications(self, batch, coins=None):
        coins = coins or {}
        for promotion in batch.promotions:
            rank = promotion.after
            title = "🌟 Promoção de destaque!" if promotion.highlighted else "🏆 Promoção!"
            division = getattr(rank, "division", None) or ""
            prefix = promotion_delivery_key(promotion) + ":"
            amount = next(
                (
                    v
                    for (game, user, key), v in coins.items()
                    if game == "lol" and user == promotion.link.user_id and key.startswith(prefix)
                ),
                0,
            )
            reward = f" · +{amount} 🪙" if amount else ""
            yield Publication(
                "achievements",
                (promotion_delivery_key(promotion),),
                title,
                f"**{safe(promotion.link.name)}** chegou a "
                f"**{rank.tier.value} {division}**!{reward}",
                cards=(
                    self.card(
                        promotion,
                        promotion.link.user_id,
                        title,
                        f"**{safe(promotion.link.name)}** chegou a "
                        f"**{rank.tier.value} {division}**!{reward}",
                    ),
                ),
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
            elif event.kind == "zero_kills":
                yield Publication(
                    "lol",
                    (key,),
                    "😅 Dia difícil",
                    f"**{name}** terminou sem abates e com {event.value} mortes. A próxima é sua!",
                )
            elif event.kind == "loss_streak":
                yield Publication(
                    "lol",
                    (key,),
                    "😅 Maré de azar",
                    f"**{name}** chegou a {event.value} derrotas seguidas. A virada vem aí!",
                )
        for link, achievements in batch.achievements:
            # Each chunk has a deterministic key and fits a Discord embed.
            ordered = sorted(achievements, key=lambda a: (a.id, a.level, a.title or ""))
            for start in range(0, len(ordered), 10):
                chunk = ordered[start : start + 10]
                identity = repr([(a.id, a.level, a.title) for a in chunk]).encode()
                key = f"challenges:{link.user_id}:" + hashlib.sha256(identity).hexdigest()
                lines = [
                    f"• **{safe(a.name)}** · {safe(a.level)}"
                    + (f" · título: {safe(a.title)}" if a.title else "")
                    + (
                        f" · +{coins[('lol', link.user_id, f'challenge:{a.id}:{a.level}')]} 🪙"
                        if coins.get(("lol", link.user_id, f"challenge:{a.id}:{a.level}"))
                        else ""
                    )
                    for a in chunk
                ]
                yield Publication(
                    "achievements",
                    (key,),
                    "🏅 Desafios conquistados",
                    f"**{safe(link.name)}**\n" + "\n".join(lines),
                    cards=tuple(
                        self.card(
                            a,
                            link.user_id,
                            "🏅 Desafio conquistado",
                            f"**{safe(link.name)}**\n{line}",
                        )
                        for a, line in zip(chunk, lines, strict=True)
                    ),
                )
        for link, masteries in batch.masteries:
            for mastery in masteries:
                champion = await self.names.resolve("champion", str(mastery.champion))
                key = f"mastery:{link.user_id}:{mastery.champion}:{mastery.level}"
                yield Publication(
                    "achievements",
                    (key,),
                    "🏅 Maestria!",
                    f"**{safe(link.name)}** chegou ao nível {mastery.level} "
                    f"de maestria com **{safe(champion)}**!",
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
