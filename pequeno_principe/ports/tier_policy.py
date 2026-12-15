from typing import Protocol

from pequeno_principe.domain.achievements import Rarity


class TierPolicy(Protocol):
    def rarity(self, event: object) -> Rarity: ...
