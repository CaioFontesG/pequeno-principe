from typing import Protocol


class UnitCosts(Protocol):
    async def cost(self, unit_api_name: str) -> int | None: ...
