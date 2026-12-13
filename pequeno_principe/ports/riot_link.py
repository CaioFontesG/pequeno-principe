from typing import Protocol

from pequeno_principe.domain.game_stats import GameLink


class RiotGameLinker(Protocol):
    async def link(
        self,
        guild_id: int,
        user_id: int,
        name: str,
        tag: str,
        platform: str = "br1",
        zoeira: bool | None = None,
    ) -> GameLink: ...
