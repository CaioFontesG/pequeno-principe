import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NowPlaying:
    guild_id: int
    user_id: int
    platform: str
    title_name: str


@dataclass(frozen=True, slots=True)
class PlayInvite:
    guild_id: int
    title_name: str
    user_ids: tuple[int, ...]
    platforms: tuple[str, ...]


def normalize_title(name: str) -> str:
    name = name.casefold().replace("™", "").replace("®", "").replace("©", "")
    return " ".join(
        "".join(" " if unicodedata.category(c).startswith("P") else c for c in name).split()
    )
