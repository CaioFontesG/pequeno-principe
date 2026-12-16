from collections.abc import Mapping


class ConfiguredRankEmblems:
    """URLs fornecidas explicitamente pela fonte de emblemas escolhida."""

    def __init__(self, urls: Mapping[tuple[str, str], str] | None = None):
        self._urls = dict(urls or {})

    def resolve(self, game: str, tier: str) -> str | None:
        return self._urls.get((game, tier))
