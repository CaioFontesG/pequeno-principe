"""Pure radio candidate normalization and filtering."""

import re
import unicodedata

from pequeno_principe.domain.music_queue import Track

NOISE = (
    r"\b(?:official music video|official video|video oficial|official audio|visualizer|"
    r"clipe oficial|lyrics|legendado|audio|remaster(?:ed)?|hd)\b"
)


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+|_", " ", value).split())


def artist_key(artist: str) -> str:
    return re.sub(r"(?:\s+topic|\s*vevo|\s+official|\s+oficial)$", "", normalize(artist)).strip()


def _version(value: str) -> bool:
    return bool(
        re.fullmatch(
            r"(?:remaster(?:ed)?(?:\s+\d{4})?|ao vivo|live|version|versao|radio edit|\d{4})",
            normalize(value),
        )
    )


def _trusted(artist: str) -> bool:
    return bool(re.search(r"(?:-\s*topic|vevo|\b(?:official|oficial))\s*$", artist, re.I))


def track_artist(track: Track) -> str:
    artist = artist_key(track.artist)
    parts = re.split(r"\s+(?:-|–|—|\|)\s+", track.title, maxsplit=1)
    if len(parts) == 2:
        left, right = (re.sub(NOISE, " ", normalize(part)).strip() for part in parts)
        if artist and (
            _trusted(track.artist) or left == artist or right == artist or _version(parts[1])
        ):
            return artist
        return left
    return artist


def title_key(track: Track) -> str:
    title = re.sub(r"\([^)]*\)|\[[^]]*\]", " ", track.title)
    parts = re.split(r"\s+(?:-|–|—|\|)\s+", title, maxsplit=1)
    artist = track_artist(track)
    if len(parts) == 2:
        left, right = (re.sub(NOISE, " ", normalize(part)).strip() for part in parts)
        if left == artist:
            title = parts[1]
        elif right == artist or _version(parts[1]) or _trusted(track.artist):
            title = parts[0]
        else:
            title = parts[1]
    title = normalize(title)
    title = re.sub(r"\b(?:feat|ft)\b.*$", " ", title)
    title = re.sub(NOISE, " ", title)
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
