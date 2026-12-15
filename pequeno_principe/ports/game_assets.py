from typing import Protocol

from pequeno_principe.domain.game_assets import AssetKey


class GameAssets(Protocol):
    async def resolve(self, key: AssetKey) -> str | None: ...
