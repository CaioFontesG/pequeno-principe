import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

IGNORED_ACHIEVEMENT_APP_IDS = frozenset({730})


@dataclass(frozen=True, slots=True)
class SteamProfile:
    steamid: str
    name: str
    avatar: str
    public: bool
    appid: int | None = None
    game_name: str | None = None


@dataclass(frozen=True, slots=True)
class SteamGame:
    appid: int
    name: str
    minutes: int


@dataclass(frozen=True, slots=True)
class SteamAchievement:
    appid: int
    apiname: str
    unlocktime: datetime
    game_name: str = ""


@dataclass(frozen=True, slots=True)
class SteamAchievementDefinition:
    apiname: str
    name: str
    description: str
    icon: str
    hidden: bool


def parse_profile_reference(reference: str) -> tuple[str, str]:
    """Return (steamid|vanity, value), rejecting unrelated URLs."""
    value = reference.strip()
    if not value:
        raise ValueError("Referência Steam inválida")
    if value.startswith("/"):
        parsed = urlsplit(value)
        if parsed.netloc:
            raise ValueError("Referência Steam inválida")
    elif "://" in value or "/" in value or "?" in value:
        parsed = urlsplit(value if "://" in value else "https://" + value)
        if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() not in {
            "steamcommunity.com",
            "www.steamcommunity.com",
        }:
            raise ValueError("Referência Steam inválida")
    else:
        if re.fullmatch(r"[0-9]{17}", value):
            return "steamid", value
        if re.fullmatch(r"[A-Za-z0-9_-]{2,32}", value) and not value.isdecimal():
            return "vanity", value
        raise ValueError("Referência Steam inválida")
    match = re.fullmatch(r"/(id|profiles)/([A-Za-z0-9_-]+)/?", parsed.path)
    if not match or parsed.fragment:
        raise ValueError("Referência Steam inválida")
    kind, value = match.groups()
    if kind == "profiles" and re.fullmatch(r"[0-9]{17}", value):
        return "steamid", value
    if kind == "id" and re.fullmatch(r"[A-Za-z0-9_-]{2,32}", value):
        return "vanity", value
    raise ValueError("Referência Steam inválida")
