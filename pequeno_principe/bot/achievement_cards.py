import re

from pequeno_principe.domain.achievements import AchievementKind, Rarity
from pequeno_principe.domain.cards import Card


def safe(value, limit):
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~])", r"\\\1", str(value or ""))[:limit]


class AchievementCardPresenter:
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
        parts = [safe(event.title_name or self.game, 100)]
        if event.kind == AchievementKind.COMPLETION:
            title = "🏆 100% concluído!"
        else:
            title = safe(event.name or "Conquista", 150)
            if event.points is not None and self.platform.unit:
                parts.append(f"{event.points} {self.platform.unit}")
            rarity = {Rarity.LEGENDARY: "💎 lendária", Rarity.RARE: "✨ rara"}.get(event.rarity, "")
            if event.rarity_percentage is not None:
                rarity += (
                    f" ({event.rarity_percentage:g}%)"
                    if rarity
                    else f"{event.rarity_percentage:g}%"
                )
            if rarity:
                parts.append(rarity)
        if amount:
            parts.append(f"+{amount} 🪙")
        return Card(title, " · ".join(parts)[:300], event.image_url)
