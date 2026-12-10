import random
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TypeVar

T = TypeVar("T")


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class SystemRandomProvider:
    def __init__(self):
        self._random = random.SystemRandom()

    def choice(self, values: Sequence[T]) -> T:
        return self._random.choice(values)
