from typing import Protocol


class RankEmblems(Protocol):
    def resolve(self, game: str, tier: str) -> str | None: ...
