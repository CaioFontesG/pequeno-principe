from pequeno_principe.domain.achievements import GameProgress, UnlockedAchievement
from pequeno_principe.ports.achievement_repository import TitleImageMemory


class AchievementIconSource:
    async def image_for(
        self, achievement: UnlockedAchievement | None, title: GameProgress
    ) -> str | None:
        return achievement.icon_url if achievement else None


class TitleCoverSource:
    async def image_for(
        self, achievement: UnlockedAchievement | None, title: GameProgress
    ) -> str | None:
        return title.cover_url


class RememberedTitleImageSource:
    def __init__(self, memory: TitleImageMemory, platform: str):
        self.memory = memory
        self.platform = platform

    async def image_for(
        self, achievement: UnlockedAchievement | None, title: GameProgress
    ) -> str | None:
        return await self.memory.last_image(self.platform, title.title_id)
