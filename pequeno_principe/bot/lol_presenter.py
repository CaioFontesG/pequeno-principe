import hashlib

import discord

from pequeno_principe.bot.achievement_cards import STYLES
from pequeno_principe.bot.game_publisher import Publication
from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.cards import Card
from pequeno_principe.domain.game_events import match_delivery_key, promotion_delivery_key
from pequeno_principe.domain.lol_queues import queue_name
from pequeno_principe.domain.lol_rarity import LolTierPolicy
from pequeno_principe.ports.tier_policy import TierPolicy


def safe(value):
    return discord.utils.escape_markdown(str(value))[:100]


class LolPresenter:
    channel_key = "lol"
    matches_title = "⚔️ Partidas de LoL"

    def __init__(self, names, policy: TierPolicy | None = None):
        self.names = names
        self.policy = policy if policy is not None else LolTierPolicy()

    def card(self, event, user_id, title, description):
        rarity = self.policy.rarity(event)
        style = STYLES[rarity]
        legendary = rarity == Rarity.LEGENDARY
        return Card(
            title[:256],
            description[:4096],
            color=style.color,
            standalone=style.standalone,
            content=f"<@{user_id}> conquistou um destaque lendário!" if legendary else None,
            mention_user_ids=(user_id,) if legendary else (),
        )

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
                reward = f" · +{amount} 🪙" if amount else ""
                yield Publication(
                    "achievements",
                    (key,),
                    f"🏆 {label} no {safe(queue_name(event.queue_id, event.game_mode))}!",
                    f"**{name}** conseguiu {event.value} {label.lower()} "
                    f"em {safe(queue_name(event.queue_id, event.game_mode))} "
                    f"· partida {safe(event.match_id)}!{reward}",
                    cards=(
                        self.card(
                            event,
                            event.link.user_id,
                            f"🏆 {label} no {safe(queue_name(event.queue_id, event.game_mode))}!",
                            f"**{name}** conseguiu {event.value} {label.lower()} "
                            f"em {safe(queue_name(event.queue_id, event.game_mode))} "
                            f"· partida {safe(event.match_id)}!{reward}",
                        ),
                    ),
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
        for match in batch.matches:
            lines = []
            for result in match.results:
                p = result.participant
                champion = safe(await self.names.resolve("champion", str(p.champion)))
                points = (
                    f"{result.points_change:+} PdL"
                    if result.points_change is not None
                    else "PdL indisponível"
                )
                outcome = "Vitória" if p.win else "Derrota"
                lines.append(
                    f"**{safe(result.link.name)}** · {champion} · {outcome}\n"
                    f"{p.kills}/{p.deaths}/{p.assists} · {result.cs_per_minute:.1f} CS/min · "
                    f"{p.damage} dano · {p.vision_score} visão · {points}"
                )
            if len(match.results) > 1 and match.group_mvp:
                lines.append(f"🏅 MVP do grupo: **{safe(match.group_mvp.link.name)}**")
            yield Publication(
                "lol",
                (match_delivery_key(match),),
                f"Partida · {safe(match.match_id)}",
                "\n".join(lines),
                True,
            )
