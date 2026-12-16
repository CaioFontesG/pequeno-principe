from dataclasses import dataclass
from enum import StrEnum


class Queue(StrEnum):
    RANKED_SOLO_5x5 = "RANKED_SOLO_5x5"
    RANKED_FLEX_SR = "RANKED_FLEX_SR"
    RANKED_TFT = "RANKED_TFT"
    RANKED_TFT_DOUBLE_UP = "RANKED_TFT_DOUBLE_UP"
    RANKED_TFT_TURBO = "RANKED_TFT_TURBO"


class Tier(StrEnum):
    IRON = "IRON"
    BRONZE = "BRONZE"
    SILVER = "SILVER"
    GOLD = "GOLD"
    PLATINUM = "PLATINUM"
    EMERALD = "EMERALD"
    DIAMOND = "DIAMOND"
    MASTER = "MASTER"
    GRANDMASTER = "GRANDMASTER"
    CHALLENGER = "CHALLENGER"


class RatedTier(StrEnum):
    GRAY = "GRAY"
    GREEN = "GREEN"
    BLUE = "BLUE"
    PURPLE = "PURPLE"
    ORANGE = "ORANGE"


@dataclass(frozen=True, slots=True)
class RatedRank:
    tier: RatedTier
    rating: int

    def __post_init__(self):
        if self.rating < 0:
            raise ValueError("Pontuação não pode ser negativa")

    @property
    def sort_key(self) -> tuple[int, int]:
        return (list(RatedTier).index(self.tier), self.rating)

    def compare(self, other: RatedRank) -> int:
        return (self.sort_key > other.sort_key) - (self.sort_key < other.sort_key)


@dataclass(frozen=True, slots=True)
class Rank:
    tier: Tier
    division: str | None
    points: int | None
    wins: int | None = None
    losses: int | None = None

    def __post_init__(self):
        if self.points is not None and self.points < 0:
            raise ValueError("Pontos não podem ser negativos")
        if self.tier in (Tier.MASTER, Tier.GRANDMASTER, Tier.CHALLENGER):
            if self.division is not None:
                raise ValueError("Mestre ou superior não tem divisão")
        elif self.division not in ("I", "II", "III", "IV"):
            raise ValueError("Divisão inválida")

    @property
    def sort_key(self) -> tuple[int, int, int]:
        return (
            list(Tier).index(self.tier),
            {None: 0, "IV": 0, "III": 1, "II": 2, "I": 3}[self.division],
            self.points if self.points is not None else 0,
        )

    def compare(self, other: Rank) -> int:
        return (self.sort_key > other.sort_key) - (self.sort_key < other.sort_key)


@dataclass(frozen=True, slots=True)
class Trait:
    name: str
    tier: int
    units: int


@dataclass(frozen=True, slots=True)
class Unit:
    name: str
    stars: int

    @property
    def api_name(self) -> str:
        """Identificador character_id da unidade no match-v1."""
        return self.name


@dataclass(frozen=True, slots=True)
class Participant:
    puuid: str
    placement: int | None
    level: int | None
    traits: tuple[Trait, ...] = ()
    units: tuple[Unit, ...] = ()
    augments: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LolParticipant:
    puuid: str
    champion: str
    win: bool
    kills: int
    deaths: int
    assists: int
    cs: int
    damage: int
    vision_score: int
    duration: int
    pentakills: int
    quadrakills: int
    team: int


@dataclass(frozen=True, slots=True)
class Mastery:
    champion: int
    level: int
    points: int


@dataclass(frozen=True, slots=True)
class Achievement:
    id: int
    name: str
    level: str
    title: str | None
    rarity_percentage: float | None = None


@dataclass(frozen=True, slots=True)
class LiveGame:
    id: int
    queue_id: int
    participants: tuple[LolParticipant, ...]
    started_at: int = 0


@dataclass(frozen=True, slots=True)
class Match:
    id: str
    participants: tuple[Participant | LolParticipant, ...]
    queue: Queue | None = None
    queue_id: int | None = None
    game_mode: str | None = None
    ended_at_ms: int | None = None
    duration: int | None = None


@dataclass(frozen=True, slots=True)
class GameLink:
    guild_id: int
    user_id: int
    game: str
    name: str
    tag: str
    puuid: str
    platform: str = "br1"
    zoeira: bool | None = False
    loss_streak: int = 0
    first_streak: int = 0


@dataclass(frozen=True, slots=True)
class RankChanged:
    game: str
    queue: str
    before: Rank
    after: Rank


@dataclass(frozen=True, slots=True)
class HighlightedMatch:
    game: str
    match: Match
