from typing import Protocol

from pequeno_principe.domain.game_pass import GamePassGame


class GamePassCatalog(Protocol):
    async def catalog(self) -> list[str]: ...

    async def names(self, product_ids: list[str]) -> list[GamePassGame]: ...
