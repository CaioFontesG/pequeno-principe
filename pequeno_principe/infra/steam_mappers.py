from datetime import UTC, datetime
from math import isfinite

from pequeno_principe.domain.steam import (
    SteamAchievement,
    SteamAchievementDefinition,
    SteamGame,
    SteamProfile,
)
from pequeno_principe.ports.game_stats import GameUnavailable


def _map(fn, data):
    try:
        return fn(data)
    except KeyError, TypeError, ValueError, OverflowError, OSError:
        pass
    raise GameUnavailable("Resposta Steam inválida")


def map_profile(data):
    def convert(d):
        steamid = str(d["steamid"])
        if len(steamid) != 17 or not steamid.isascii() or not steamid.isdecimal():
            raise ValueError
        gameid = str(d.get("gameid", ""))
        appid = None
        if gameid.isascii() and gameid.isdecimal() and len(gameid) <= 10:
            appid = int(gameid)
        if appid is not None and not 0 < appid <= 4294967295:
            appid = None
        return SteamProfile(
            steamid,
            str(d.get("personaname", "")),
            str(d.get("avatarfull", "")),
            d.get("communityvisibilitystate") == 3,
            appid,
            str(d["gameextrainfo"]) if d.get("gameextrainfo") else None,
        )

    return _map(convert, data)


def map_game(data):
    return _map(
        lambda d: SteamGame(
            int(d["appid"]), str(d.get("name", "")), int(d.get("playtime_forever", 0))
        ),
        data,
    )


def map_achievement(data, appid, game_name=""):
    return _map(
        lambda d: SteamAchievement(
            appid, str(d["apiname"]), datetime.fromtimestamp(int(d["unlocktime"]), UTC), game_name
        ),
        data,
    )


def map_definition(data):
    return _map(
        lambda d: SteamAchievementDefinition(
            str(d["name"]),
            str(d.get("displayName", "")),
            str(d.get("description", "")),
            str(d.get("icon", "")),
            bool(int(d.get("hidden", 0))),
        ),
        data,
    )


def map_percentages(data):
    def convert(items):
        result = {}
        for item in items:
            value = float(item["percent"])
            if not isfinite(value) or not 0 <= value <= 100:
                raise ValueError
            result[str(item["name"])] = value
        return result

    return _map(convert, data)
