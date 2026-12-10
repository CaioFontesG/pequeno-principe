from typing import Protocol


class WordRewards(Protocol):
    async def reward(self, guild_id: int, user_id: int, day: str, kind: str) -> bool: ...
