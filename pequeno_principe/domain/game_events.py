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


def promotion_delivery_key(promotion: Promotion) -> str:
    rank = promotion.after
    division = rank.division if isinstance(rank, Rank) else None
    return (
        f"promotion:{promotion.link.user_id}:{promotion.queue.value}:"
        f"{rank.tier.value}:{division or '-'}"
    )


def match_delivery_key(match: RankedMatchEvent) -> str:
    return f"match:{match.match_id}"
