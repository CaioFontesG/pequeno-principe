import hashlib

import discord

from pequeno_principe.bot.game_publisher import Publication
from pequeno_principe.domain.game_events import match_delivery_key, promotion_delivery_key


def safe(value):
    return discord.utils.escape_markdown(str(value))[:100]


class LolPresenter:
    channel_key = "lol"
    matches_title = "⚔️ Partidas de LoL"

    def __init__(self, names):
        self.names = names

    async def publications(self, batch):
        for promotion in batch.promotions:
            rank = promotion.after
            title = "🌟 Promoção de destaque!" if promotion.highlighted else "🏆 Promoção!"
            division = getattr(rank, "division", None) or ""
            yield Publication(
                "achievements",
                (promotion_delivery_key(promotion),),
                title,
                f"**{safe(promotion.link.name)}** chegou a **{rank.tier.value} {division}**!",
            )
        for event in batch.lol_events:
            key = f"lol-event:{event.link.user_id}:{event.match_id}:{event.kind}"
            name = safe(event.link.name)
            if event.kind in ("pentakill", "quadrakill"):
                label = "Pentakill" if event.kind == "pentakill" else "Quadrakill"
                yield Publication(
                    "achievements",
                    (key,),
                    f"🏆 {label}!",
                    f"**{name}** conseguiu {event.value} {label.lower()} "
                    f"na partida {safe(event.match_id)}!",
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
                    for a in chunk
                ]
                yield Publication(
                    "achievements",
                    (key,),
                    "🏅 Desafios conquistados",
                    f"**{safe(link.name)}**\n" + "\n".join(lines),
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
