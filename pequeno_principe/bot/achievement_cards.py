import re
from dataclasses import dataclass

from pequeno_principe.domain.achievements import AchievementKind, Rarity
from pequeno_principe.domain.cards import Card


def safe(value, limit):
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~])", r"\\\1", str(value or ""))[:limit]


@dataclass(frozen=True, slots=True)
class CardStyle:
    color: int | None = None
    standalone: bool = False
    image: str = "thumbnail"


STYLES = {
    Rarity.COMMON: CardStyle(),
    Rarity.UNCOMMON: CardStyle(color=0x3498DB),
    Rarity.RARE: CardStyle(color=0x9B59B6, standalone=True, image="hero"),
    Rarity.LEGENDARY: CardStyle(color=0xF1C40F, standalone=True, image="cover"),
}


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
        rarity = (
            Rarity.LEGENDARY
            if event.kind == AchievementKind.COMPLETION
            else event.rarity
            if event.kind == AchievementKind.ACHIEVEMENT
            else Rarity.COMMON
        )
        rarity = rarity or Rarity.COMMON
        style = STYLES[rarity]
        game = safe(event.title_name or self.game, 300)
        name = safe(event.name or "Conquista", 150)
        points = (
            f"{event.points} {safe(self.platform.unit, 100)}"
            if event.points is not None and self.platform.unit
            else ""
        )
        percentage = f"{event.rarity_percentage:g}%" if event.rarity_percentage is not None else ""
        if style.standalone:
            percentage = percentage.replace(".", ",")
            fields = []
            if rarity == Rarity.RARE and percentage:
                fields.append(("% dos jogadores", percentage, True))
            if amount:
                fields.append((f"+{amount} moedas"[:256], "🪙", True))
            if rarity == Rarity.RARE:
                description = f"## {name}\n" + " · ".join(filter(None, (self.author, game, points)))
                title = "💎 Conquista rara"
                content, mentions = None, ()
            else:
                description = f"## {name}"
                if percentage:
                    description += f"\nSó {percentage} dos jogadores do mundo têm"
                fields.insert(
                    0, ("Jogo", " · ".join(filter(None, (game, points)))[:1024] or "—", False)
                )
                if event.kind == AchievementKind.COMPLETION:
                    title = "🏆 100% concluído!"
                    description = f"**{self.author}** concluiu 100% de **{game}**!"
                    content = f"<@{event.player.user_id}> concluiu 100% de um jogo!"[:2000]
                else:
                    title = "🏆 Conquista lendária"
                    content = f"<@{event.player.user_id}> conquistou uma conquista lendária!"[:2000]
                mentions = (event.player.user_id,)
            return Card(
                title,
                description[:4096],
                event.image_url if style.image == "cover" else None,
                color=style.color,
                hero_url=(event.cover_url or event.image_url)
                if style.image == "cover"
                else event.image_url,
                fields=tuple(fields),
                standalone=style.standalone,
                content=content,
                mention_user_ids=mentions,
            )
        parts = [safe(event.title_name or self.game, 100)]
        if event.kind == AchievementKind.COMPLETION:
            title = "🏆 100% concluído!"
        else:
            title = name
            if points:
                parts.append(points)
            if percentage:
                if rarity == Rarity.UNCOMMON:
                    percentage = f"**{percentage.replace('.', ',')}**"
                parts.append(percentage)
        if amount:
            parts.append(f"+{amount} 🪙")
        return Card(title, " · ".join(parts)[:300], event.image_url, color=style.color)
