from collections.abc import Sequence

from pequeno_principe.domain.achievements import GameProgress, UnlockedAchievement
from pequeno_principe.domain.images import https_url
from pequeno_principe.ports.images import ImageSource


class FallbackImageResolver:
    def __init__(self, sources: Sequence[ImageSource]):
        self.sources = sources

    async def resolve(
        self, achievement: UnlockedAchievement | None, title: GameProgress
    ) -> str | None:
        for source in self.sources:
            try:
                if url := https_url(await source.image_for(achievement, title)):
                    return url
            except Exception:
                continue
        return None
