from dataclasses import dataclass

from pequeno_principe.domain.game_stats import GameLink, Match, Queue, Rank, RatedRank, Trait, Unit


@dataclass(frozen=True, slots=True)
class Promotion:
    link: GameLink
    queue: Queue
    before: Rank | RatedRank
    after: Rank | RatedRank
    highlighted: bool


@dataclass(frozen=True, slots=True)
class MatchResult:
    link: GameLink
    placement: int
    level: int | None
    traits: tuple[Trait, ...]
    three_star_units: tuple[Unit, ...]
    points_change: int | None


@dataclass(frozen=True, slots=True)
class RankedMatchEvent:
    game: str
    guild_id: int
    queue: Queue
    match_id: str
    results: tuple[MatchResult, ...]


@dataclass(frozen=True, slots=True)
class EventBatch:
    promotions: tuple[Promotion, ...]
    matches: tuple[RankedMatchEvent, ...]


@dataclass(frozen=True, slots=True)
class SnapshotDiff:
    link: GameLink
    previous_ranks: dict[Queue, Rank | RatedRank]
    current_ranks: dict[Queue, Rank | RatedRank]
    new_matches: tuple[Match, ...]
    # None means the complete queue counts are unknown (e.g. truncated history).
    new_match_counts: dict[Queue, int] | None = None
