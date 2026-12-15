from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.game_events import MatchResult, Promotion, TftThreeStarEvent
from pequeno_principe.domain.game_stats import Rank
from pequeno_principe.domain.lol_rank_data import RANK_RARITY


class TftTierPolicy:
    """A maior raridade aplicável vence: lendária, rara, incomum, comum."""

    def rarity(self, event: object) -> Rarity:
        if isinstance(event, TftThreeStarEvent):
            return Rarity.LEGENDARY if event.cost >= 5 else Rarity.RARE
        if isinstance(event, MatchResult):
            if event.placement == 1:
                return Rarity.RARE if event.first_streak >= 2 else Rarity.UNCOMMON
            return Rarity.COMMON
        if isinstance(event, Promotion) and isinstance(event.after, Rank):
            tier = event.after.tier
            if tier in RANK_RARITY:
                return RANK_RARITY[tier]
            if event.before.tier != tier:
                return Rarity.UNCOMMON
        return Rarity.COMMON
