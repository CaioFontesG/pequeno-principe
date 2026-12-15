from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Protocol

from pequeno_principe.domain.achievements import LinkedPlayer


class BudgetGauge(Protocol):
    def __call__(self) -> int: ...


class PollingSchedule(Protocol):
    def presence_due(self, now: float) -> bool: ...

    def observe_presence(self, presence: Mapping[str, str | None] | None, now: float) -> None: ...

    def due(self, players: Sequence[LinkedPlayer], now: float) -> list[LinkedPlayer]: ...

    def attempted(self, player_ids: Iterable[str], now: float) -> None: ...

    def forget_except(self, player_ids: Collection[str]) -> None: ...
