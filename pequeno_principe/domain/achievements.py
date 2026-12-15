from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from urllib.parse import urlsplit


def https_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    if any(char.isspace() or ord(char) < 32 or 127 <= ord(char) <= 159 for char in value):
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme == "https" and parsed.hostname else None
    except ValueError:
        return None


class Rarity(StrEnum):
    COMMON = "common"
    RARE = "rare"
    LEGENDARY = "legendary"


def classify_rarity(percentage: float | None) -> Rarity:
    if percentage is not None and percentage < 1:
        return Rarity.LEGENDARY
    if percentage is not None and percentage < 5:
        return Rarity.RARE
    return Rarity.COMMON


@dataclass(frozen=True, slots=True)
class PlayerAccount:
    platform: str
    player_id: str
    name: str


@dataclass(frozen=True, slots=True)
class PlayerProfile:
    player_id: str
    name: str
    score: int | None
    avatar_url: str | None = None


@dataclass(frozen=True, slots=True)
class GameProgress:
    title_id: str
    name: str
    unlocked: int
    total: int | None
    score: int | None
    total_score: int | None
    last_played: datetime | None

    @property
    def completed(self) -> bool:
        return bool(
            (
                self.total_score is not None
                and self.total_score > 0
                and self.score is not None
                and self.score >= self.total_score
            )
            or (self.total is not None and self.total > 0 and self.unlocked >= self.total)
        )


@dataclass(frozen=True, slots=True)
class UnlockedAchievement:
    id: str
    title_id: str
    title_name: str
    name: str
    points: int | None
    rarity_percentage: float | None
    unlocked_at: datetime | None
    icon_url: str | None = None

    @property
    def rarity(self) -> Rarity:
        return classify_rarity(self.rarity_percentage)


@dataclass(frozen=True, slots=True)
class LinkedPlayer:
    guild_id: int
    user_id: int
    platform: str
    player_id: str
    name: str
    linked_at: datetime


class AchievementKind(StrEnum):
    ACHIEVEMENT = "achievement"
    COMPLETION = "completion"
    MILESTONE = "milestone"


@dataclass(frozen=True, slots=True)
class AchievementEvent:
    kind: AchievementKind
    player: LinkedPlayer
    key: str  # Stable across unlink/relink for this guild, user and platform.
    occurred_at: datetime
    title_id: str | None = None
    title_name: str | None = None
    name: str | None = None
    points: int | None = None
    rarity_percentage: float | None = None
    value: int | None = None
    icon_url: str | None = None

    @property
    def rarity(self) -> Rarity:
        return classify_rarity(self.rarity_percentage)


@dataclass(frozen=True, slots=True)
class AchievementSession:
    player: LinkedPlayer
    title_id: str | None
    title_name: str | None
    events: tuple[AchievementEvent, ...]


SCORE_MILESTONES = (10_000, 25_000, 50_000, 100_000)


def crossed_milestones(before: int | None, after: int) -> tuple[int, ...]:
    if before is None:
        return ()
    return tuple(value for value in SCORE_MILESTONES if before < value <= after)


def group_sessions(
    events: list[AchievementEvent], gap: timedelta = timedelta(hours=3)
) -> list[AchievementSession]:
    groups: dict[tuple[int, int, str, str | None], list[AchievementEvent]] = {}
    for event in events:
        if event.kind in (AchievementKind.ACHIEVEMENT, AchievementKind.COMPLETION):
            player = event.player
            groups.setdefault(
                (player.guild_id, player.user_id, player.platform, event.title_id), []
            ).append(event)
    sessions = []
    for group in groups.values():
        group.sort(key=lambda event: (event.occurred_at, event.key))
        current: list[AchievementEvent] = []
        for event in group:
            if current and event.occurred_at - current[-1].occurred_at > gap:
                first = current[0]
                sessions.append(
                    AchievementSession(
                        first.player, first.title_id, first.title_name, tuple(current)
                    )
                )
                current = []
            current.append(event)
        if current:
            first = current[0]
            sessions.append(
                AchievementSession(first.player, first.title_id, first.title_name, tuple(current))
            )
    return sorted(
        sessions,
        key=lambda s: (
            s.events[0].occurred_at,
            s.player.guild_id,
            s.player.user_id,
            s.player.platform,
            s.title_id or "",
            s.events[0].key,
        ),
    )
