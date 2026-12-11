"""Pure radio candidate normalization and filtering."""

import re
import unicodedata

from pequeno_principe.domain.music_queue import Track


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())


def artist_key(artist: str) -> str:
    return re.sub(r"\s+(?:topic|vevo)$", "", normalize(artist)).strip()


def title_key(track: Track) -> str:
    title = re.sub(r"\([^)]*\)|\[[^]]*\]", " ", track.title)
    title = normalize(title)
    artist = artist_key(track.artist)
    if artist:
        title = re.sub(r"\b" + re.escape(artist) + r"\b", " ", title)
    title = re.sub(r"\b(?:feat|ft)\b.*$", " ", title)
    title = re.sub(
        r"\b(?:official video|clipe oficial|lyrics|legendado|audio|remaster(?:ed)?|hd)\b",
        " ",
        title,
    )
    return " ".join(title.split())


def eligible(track: Track, max_duration: float) -> bool:
    title = normalize(track.title)
    forbidden = (
        r"\b(?:\d+\s*(?:hour|hours|hora|horas)|full album|album completo|mix|"
        r"compilation|coletanea|loop|live stream|24 7)\b"
    )
    return bool(
        track.id
        and track.duration is not None
        and 90 <= track.duration <= min(600, max_duration)
        and not re.search(forbidden, title)
    )
