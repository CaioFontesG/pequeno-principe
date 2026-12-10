from collections.abc import Sequence
from datetime import datetime
from typing import Protocol, TypeVar

T = TypeVar("T")


class Clock(Protocol):
    def now(self) -> datetime: ...


class RandomProvider(Protocol):
    def choice(self, values: Sequence[T]) -> T: ...
