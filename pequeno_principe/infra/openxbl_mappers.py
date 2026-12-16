import logging
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from pequeno_principe.domain.achievements import (
    GameProgress,
    PlayerProfile,
    UnlockedAchievement,
)
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.domain.images import https_url

_logger = logging.getLogger(__name__)
_warned: set[str] = set()
_MAX_WARNINGS = 128


def warn(name):
    if name not in _warned and len(_warned) < _MAX_WARNINGS:
        _warned.add(name)
        _logger.warning("Campo ausente ou inválido: %s", name)


def field(obj, name, expected):
    value = obj.get(name)
    if not isinstance(value, expected):
        warn(name)
        return None
    return value


def numeric_field(obj, name):
    value = field(obj, name, (str, int))
    result = number(value)
    if value is not None and result is None:
        warn(name)
    return result


def timestamp_field(obj, name):
    value = field(obj, name, str)
    result = timestamp(value)
    if value is not None and result is None and not value.startswith("0001-"):
        warn(name)
    return result


def number(value):
    try:
        result = int(value)
        return result if result >= 0 else None
    except TypeError, ValueError, OverflowError:
        return None


def timestamp(value):
    if not isinstance(value, str) or value.startswith("0001-"):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.replace(tzinfo=UTC) if result.tzinfo is None else result.astimezone(UTC)
    except ValueError:
        return None


def mapping(value):
    return value if isinstance(value, dict) else {}


def sequence(value):
    return value if isinstance(value, list) else []


def catalog_image(images):
    for purpose in ("SuperHeroArt", "TitledHeroArt", "BoxArt", "Poster"):
        for image in sequence(images):
            image = mapping(image)
            url = image.get("Uri")
            if image.get("ImagePurpose") != purpose or not isinstance(url, str):
                continue
            url = "https:" + url if url.startswith("//") else url
            if not https_url(url):
                continue
            try:
                parsed = urlsplit(url)
            except ValueError:
                continue
            if (
                parsed.scheme == "https"
                and parsed.hostname == "store-images.s-microsoft.com"
                and not parsed.username
                and not parsed.password
            ):
                return url
    return None


def game_pass_game(item):
    item = mapping(item)
    product_id = item.get("ProductId")
    localized = sequence(item.get("LocalizedProperties"))
    localized = mapping(localized[0]) if localized else {}
    name = localized.get("ProductTitle")
    if (
        not isinstance(product_id, str)
        or not product_id
        or not isinstance(name, str)
        or not name.strip()
    ):
        return None
    description = localized.get("ShortDescription")
    genre = mapping(item.get("Properties")).get("Category")
    platforms = set()
    for availability in sequence(item.get("DisplaySkuAvailabilities")):
        sku = mapping(mapping(availability).get("Sku"))
        for package in sequence(mapping(sku.get("Properties")).get("Packages")):
            for dependency in sequence(mapping(package).get("PlatformDependencies")):
                platform = mapping(dependency).get("PlatformName")
                if platform == "Windows.Xbox":
                    platforms.add("Xbox")
                elif platform == "Windows.Desktop":
                    platforms.add("PC")
    return GamePassGame(
        product_id,
        name,
        description if isinstance(description, str) and description.strip() else None,
        genre if isinstance(genre, str) and genre.strip() else None,
        tuple(x for x in ("Xbox", "PC") if x in platforms) or None,
        f"https://www.xbox.com/pt-BR/games/store/-/{product_id}"
        if re.fullmatch(r"[A-Za-z0-9]{1,32}", product_id)
        else None,
        catalog_image(localized.get("Images")),
    )


def profile(item, player_id):
    settings = {
        str(x.get("id")): x.get("value")
        for x in sequence(field(item, "settings", list))
        if isinstance(x, dict)
    }
    return PlayerProfile(
        player_id,
        field(settings, "Gamertag", str) or "",
        numeric_field(settings, "Gamerscore"),
        field(settings, "GameDisplayPicRaw", str) or None,
    )


def game(item):
    achievement = mapping(field(item, "achievement", dict))
    history = mapping(field(item, "titleHistory", dict))
    return GameProgress(
        str(field(item, "titleId", (str, int)) or ""),
        field(item, "name", str) or "",
        numeric_field(achievement, "currentAchievements") or 0,
        numeric_field(achievement, "totalAchievements"),
        numeric_field(achievement, "currentGamerscore"),
        numeric_field(achievement, "totalGamerscore"),
        timestamp_field(history, "lastTimePlayed"),
        https_url(item.get("displayImage")),
    )


def achievement(item, title_id):
    points = next(
        (
            numeric_field(r, "value")
            for r in sequence(field(item, "rewards", list))
            if isinstance(r, dict) and r.get("type") == "Gamerscore"
        ),
        None,
    )
    try:
        rarity = float(
            field(mapping(field(item, "rarity", dict)), "currentPercentage", (str, int, float))
        )
        if not 0 <= rarity <= 100:
            warn("currentPercentage")
            rarity = None
    except TypeError, ValueError, OverflowError:
        warn("currentPercentage")
        rarity = None
    return UnlockedAchievement(
        str(field(item, "id", (str, int)) or ""),
        title_id,
        "",
        field(item, "name", str) or "",
        points,
        rarity,
        timestamp_field(mapping(field(item, "progression", dict)), "timeUnlocked"),
        next(
            (
                url
                for asset in sequence(item.get("mediaAssets"))
                if isinstance(asset, dict) and asset.get("type") == "Icon"
                if (url := https_url(asset.get("url"))) is not None
            ),
            None,
        ),
        (item.get("description") if isinstance(item.get("description"), str) else "").strip()[:300]
        or None,
    )


def current_game(item):
    if str(field(item, "state", str) or "").casefold() != "online":
        return None
    for device in sequence(field(item, "devices", list)):
        for title in sequence(field(mapping(device), "titles", list)):
            title = mapping(title)
            name = field(title, "name", str)
            if (
                isinstance(name, str)
                and name.strip()
                and str(title.get("state", "Active")).casefold() == "active"
                and str(title.get("placement", "")).casefold() != "background"
                and name.casefold() not in {"home", "online", "dashboard", "xbox dashboard"}
            ):
                return name
    return None
