from enum import StrEnum
from urllib.parse import parse_qs, urlsplit


class LinkKind(StrEnum):
    SEARCH = "search"
    TRACK = "track"
    PLAYLIST = "playlist"
    SPOTIFY_TRACK = "spotify_track"
    SPOTIFY_UNSUPPORTED = "spotify_unsupported"
    FORBIDDEN = "forbidden"


def classify(value: str) -> LinkKind:
    value = value.strip()
    if not value:
        return LinkKind.FORBIDDEN
    if "://" not in value and not value.startswith(("//", "www.")):
        if any(c in value for c in ("\n", "\r")) or value.lower().startswith(
            ("file:", "http:", "https:", "ftp:")
        ):
            return LinkKind.FORBIDDEN
        return LinkKind.SEARCH
    try:
        url = urlsplit(value if not value.startswith("www.") else "https://" + value)
        host = (url.hostname or "").lower()
        if url.scheme not in {"http", "https"} or url.username or url.password:
            return LinkKind.FORBIDDEN
        if url.port not in (None, 80, 443):
            return LinkKind.FORBIDDEN
    except ValueError:
        return LinkKind.FORBIDDEN
    if host == "open.spotify.com":
        parts = url.path.strip("/").split("/")
        if len(parts) == 2 and parts[0] == "track" and parts[1].isalnum():
            return LinkKind.SPOTIFY_TRACK
        return LinkKind.SPOTIFY_UNSUPPORTED
    if host in {"youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com"}:
        return (
            LinkKind.PLAYLIST
            if "list" in parse_qs(url.query) or url.path == "/playlist"
            else LinkKind.TRACK
        )
    if host == "youtu.be":
        return LinkKind.PLAYLIST if "list" in parse_qs(url.query) else LinkKind.TRACK
    if host in {"soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"}:
        return LinkKind.PLAYLIST if "/sets/" in url.path else LinkKind.TRACK
    return LinkKind.FORBIDDEN
