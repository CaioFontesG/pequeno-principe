from typing import Protocol


class TftUnitCatalog(Protocol):
    async def cost_for(self, api_name: str) -> int | None: ...
