from datetime import datetime
from typing import NamedTuple, Protocol

from pequeno_principe.domain.rewards import RewardClaim


class LedgerEntry(NamedTuple):
    amount: int
    reason: str
    created_at: datetime


class RewardRepository(Protocol):
    async def award(self, claim: RewardClaim, day: str, cap: int) -> int: ...

    async def history(self, guild_id: int, user_id: int, limit: int) -> list[LedgerEntry]: ...
