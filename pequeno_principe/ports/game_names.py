from typing import Protocol


class GameNameResolver(Protocol):
    async def resolve(self, kind: str, identifier: str) -> str: ...
