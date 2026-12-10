from collections.abc import Callable
from typing import Protocol

from pequeno_principe.domain.fun import Quote
from pequeno_principe.ports.core import RandomProvider


class QuoteRepository(Protocol):
    async def add(self, quote: Quote) -> Quote | None: ...
    async def random(
        self,
        guild_id: int,
        author_id: int | None,
        rng: RandomProvider,
        visible: Callable[[int], bool] = lambda _: True,
    ) -> Quote | None: ...
    async def get(self, guild_id: int, quote_id: int) -> Quote | None: ...
    async def delete(self, guild_id: int, quote_id: int, author_id: int | None) -> bool: ...
