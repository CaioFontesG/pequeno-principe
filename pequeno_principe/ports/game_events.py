from typing import Protocol

from pequeno_principe.domain.game_events import (
    CollectorResult,
    LolSpecialEvent,
    SnapshotDiff,
    SnapshotUpdate,
)
from pequeno_principe.domain.game_stats import GameLink, Queue


class GameCollector(Protocol):
    name: str

    async def collect(self, link: GameLink, previous: str | None) -> CollectorResult: ...


class MatchSummarizer(Protocol):
    def summarize(self, link, participant, delta): ...

    def special_events(
        self, snapshot: SnapshotDiff, queues: frozenset[Queue]
    ) -> tuple[tuple[LolSpecialEvent, ...], SnapshotUpdate | None]: ...
