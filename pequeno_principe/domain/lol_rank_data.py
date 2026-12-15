"""Approximate top-of-ladder percentages, Solo/Duo, all regions, 2026-12-15.

Source: https://lolprofile.net/statistics (distribution varies by season).
The product policy intentionally groups Platinum and Emerald with Diamond.
"""

from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.game_stats import Tier

RANK_TOP_PERCENT = {
    Tier.PLATINUM: 36.8,
    Tier.EMERALD: 18.4,
    Tier.DIAMOND: 4.7,
    Tier.MASTER: 0.62,
}

RANK_RARITY = {
    Tier.PLATINUM: Rarity.RARE,
    Tier.EMERALD: Rarity.RARE,
    Tier.DIAMOND: Rarity.RARE,
    Tier.MASTER: Rarity.LEGENDARY,
    Tier.GRANDMASTER: Rarity.LEGENDARY,
    Tier.CHALLENGER: Rarity.LEGENDARY,
}
