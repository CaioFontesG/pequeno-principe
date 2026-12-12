from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class WeeklyMatch:
    guild_id: int
    user_id: int
    game: str
    match_id: str
    queue: str
    success: bool
    placement: int | None
    main_choice: str | None
    pentas: int
    points_change: int | None
    played_at: datetime


@dataclass(frozen=True, slots=True)
class WeeklyAchievement:
    user_id: int
    platform: str
    title_name: str | None
    name: str | None
    points: int | None
    rarity_percentage: float | None
