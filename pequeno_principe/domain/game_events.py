from dataclasses import dataclass

from pequeno_principe.domain.game_stats import (
    Achievement,
    GameLink,
    LolParticipant,
    Mastery,
    Match,
    Queue,
    Rank,
    RatedRank,
    Trait,
    Unit,
)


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
    first_streak: int = 0


@dataclass(frozen=True, slots=True)
class TftThreeStarEvent:
    link: GameLink
    match_id: str
    unit: Unit
    cost: int


@dataclass(frozen=True, slots=True)
class LolMatchResult:
    link: GameLink
    participant: LolParticipant
    points_change: int | None

    @property
    def cs_per_minute(self) -> float:
        if not self.participant.duration:
            return 0.0
        return self.participant.cs * 60 / self.participant.duration


@dataclass(frozen=True, slots=True)
class RankedMatchEvent:
    game: str
    guild_id: int
    queue: Queue
    match_id: str
    results: tuple[MatchResult | LolMatchResult, ...]
    queue_id: int | None = None
    game_mode: str | None = None
    ended_at_ms: int | None = None
    duration: int | None = None

    @property
    def group_mvp(self) -> LolMatchResult | None:
        results = [result for result in self.results if isinstance(result, LolMatchResult)]
        return max(
            results,
            key=lambda r: (
                (r.participant.kills + r.participant.assists) / max(r.participant.deaths, 1),
                r.participant.damage,
            ),
            default=None,
        )


@dataclass(frozen=True, slots=True)
class LolSpecialEvent:
    link: GameLink
    match_id: str
    kind: str
    value: int
    queue_id: int | None = None
    game_mode: str | None = None

    # Future rarity classification belongs to the event kind, never the queue.
    champion_id: str | None = None
    duration: int | None = None
    ended_at_ms: int | None = None


@dataclass(frozen=True, slots=True)
class EventBatch:
    promotions: tuple[Promotion, ...]
    matches: tuple[RankedMatchEvent, ...]
    achievements: tuple[tuple[GameLink, tuple[Achievement, ...]], ...] = ()
    masteries: tuple[tuple[GameLink, tuple[Mastery, ...]], ...] = ()
    lol_events: tuple[LolSpecialEvent, ...] = ()
    snapshot_updates: tuple[tuple[GameLink, SnapshotUpdate], ...] = ()
    challenge_level_changes: frozenset[tuple[int, int, str]] = frozenset()
    tft_events: tuple[TftThreeStarEvent, ...] = ()


@dataclass(frozen=True, slots=True)
class CollectorResult:
    snapshot: str
    achievements: tuple[Achievement, ...] = ()
    masteries: tuple[Mastery, ...] = ()
    challenge_level_changes: frozenset[tuple[int, int, str]] = frozenset()


@dataclass(frozen=True, slots=True)
class SnapshotUpdate:
    loss_streak: int | None = None
    first_streak: int | None = None


@dataclass(frozen=True, slots=True)
class SnapshotDiff:
    link: GameLink
    previous_ranks: dict[Queue, Rank | RatedRank]
    current_ranks: dict[Queue, Rank | RatedRank]
    new_matches: tuple[Match, ...]
    # None means the complete queue counts are unknown (e.g. truncated history).
    new_match_counts: dict[Queue, int] | None = None
    rank_read_after_history: bool = False


def promotion_delivery_key(promotion: Promotion) -> str:
    rank = promotion.after
    division = rank.division if isinstance(rank, Rank) else None
    return (
        f"promotion:{promotion.link.user_id}:{promotion.queue.value}:"
        f"{rank.tier.value}:{division or '-'}"
    )


def match_delivery_key(match: RankedMatchEvent) -> str:
    return f"match:{match.match_id}"
