from typing import Protocol

from pequeno_principe.domain.auto_betting import AutoBet


class AutoBetRepository(Protocol):
    async def create(
        self, market: AutoBet, creator_id: int, question: str, players: set[int]
    ) -> AutoBet | None: ...
    async def pending(self) -> list[AutoBet]: ...
    async def mark_resolved(self, bet_id: int) -> None: ...
