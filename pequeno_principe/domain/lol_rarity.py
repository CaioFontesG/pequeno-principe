from pequeno_principe.domain.achievements import Rarity, classify_rarity
from pequeno_principe.domain.game_events import LolSpecialEvent, Promotion
from pequeno_principe.domain.game_stats import Achievement
from pequeno_principe.domain.lol_rank_data import RANK_RARITY


class LolTierPolicy:
    def rarity(self, event: object) -> Rarity:
        if isinstance(event, Promotion):
            if event.before.tier == event.after.tier:
                return Rarity.COMMON
            return RANK_RARITY.get(event.after.tier, Rarity.UNCOMMON)
        if isinstance(event, LolSpecialEvent):
            return Rarity.RARE if event.kind == "pentakill" else Rarity.COMMON
        if isinstance(event, Achievement):
            if event.rarity_percentage is not None:
                return classify_rarity(event.rarity_percentage)
            if event.level in ("GRANDMASTER", "CHALLENGER"):
                return Rarity.LEGENDARY
            if event.level in ("DIAMOND", "MASTER"):
                return Rarity.RARE
            if event.level == "PLATINUM":
                return Rarity.UNCOMMON
        return Rarity.COMMON
