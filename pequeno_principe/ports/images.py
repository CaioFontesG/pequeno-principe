from typing import Protocol

from pequeno_principe.domain.achievements import GameProgress, UnlockedAchievement


class ImageSource(Protocol):
    async def image_for(
        self, achievement: UnlockedAchievement | None, title: GameProgress
    ) -> str | None: ...
