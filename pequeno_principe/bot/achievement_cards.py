import re

import discord

from pequeno_principe.bot.card_theme import STYLES, standard_footer, truncate
from pequeno_principe.domain.achievements import AchievementKind, Rarity
from pequeno_principe.domain.cards import Card, CardAuthor


def safe(value, limit):
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~])", r"\\\1", str(value or ""))[:limit]


def escape_text(value, limit):
    text = discord.utils.escape_mentions(discord.utils.escape_markdown(str(value or "")))
    text = text.replace("<@", "<\u200b@").replace("<#", "<\u200b#")
    text = re.sub(r"(?m)^([ \t]*)(?=(?:\d+[.)]|#|-#|>|-|\*)\s)", lambda m: m[1] + "\u200b", text)
    return truncate(text, limit)


class AchievementCardPresenter:
    def identity(self, event):
        return f"{event.player.platform}|{event.player.user_id}|{event.key}"

    def __init__(self, platform_presenter, author, game, coins):
        self.platform = platform_presenter
        self.author, self.game, self.coins = author, game, coins or {}

    def header(self, batch, index):
        continuation = " · continuação" if index else ""
        return (
            f"{self.platform.emoji} Conquistas {self.platform.label}\n"
            f"**{self.author}** · **{safe(self.game, 300)}**{continuation}"
        )[:2000]

    def card(self, event):
        amount = self.coins.get((event.player.platform, event.player.user_id, event.key), 0)
        rarity = Rarity.LEGENDARY if event.kind == AchievementKind.COMPLETION else event.rarity
        style = STYLES[rarity]
        game = escape_text(event.title_name or self.game, 300) or "—"
        name = escape_text(event.name or "Conquista", 150)
        points = (
            f"{event.points} {escape_text(self.platform.unit, 100)}"
            if event.points is not None and self.platform.unit
            else ""
        )
        percentage = (
            f"{event.rarity_percentage:g}".replace(".", ",") + "% dos jogadores"
            if event.rarity_percentage is not None
            else ""
        )
        text = escape_text((event.description or "").strip(), 600)
        description = f"*{text}*" if text else ""
        common = dict(
            image_url=event.image_url,
            color=style.color,
            author=CardAuthor(truncate(self.author, 256)),
            footer=standard_footer(self.platform.label),
            timestamp=event.occurred_at,
        )
        if event.kind == AchievementKind.COMPLETION:
            fields = [("Jogo", truncate(" · ".join(filter(None, (game, points))), 1024), False)]
            if amount:
                fields.append(("Recompensa", f"+{amount} moedas 🪙", True))
            return Card(
                "🏆 100% concluído!",
                f"**{self.author}** concluiu 100% de **{game}**!",
                hero_url=event.cover_url,
                fields=tuple(fields),
                standalone=True,
                content=f"<@{event.player.user_id}> concluiu 100% de um jogo!",
                mention_user_ids=(event.player.user_id,),
                **common,
            )
        if style.standalone:
            fields = [("Jogo", game, True)]
            if percentage:
                fields.append(("Raridade", percentage, True))
            if amount:
                fields.append(("Recompensa", f"+{amount} moedas 🪙", True))
            legendary = rarity == Rarity.LEGENDARY
            return Card(
                truncate(f"Conquista {'lendária' if legendary else 'rara'} · {name}", 256),
                description,
                hero_url=event.cover_url if legendary else None,
                fields=tuple(fields),
                standalone=True,
                content=(
                    f"<@{event.player.user_id}> conquistou uma conquista lendária!"
                    if legendary
                    else None
                ),
                mention_user_ids=(event.player.user_id,) if legendary else (),
                **common,
            )
        title = truncate(" · ".join(filter(None, (name, points))), 256)
        lines = [description, percentage, f"+{amount} 🪙" if amount else ""]
        return Card(title, "\n".join(filter(None, lines)), **common)
