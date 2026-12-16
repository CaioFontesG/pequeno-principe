from typing import Protocol


class StoreCovers(Protocol):
    async def covers(self, product_ids: list[str]) -> dict[str, str]: ...
