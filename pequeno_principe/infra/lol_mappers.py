import math

from pequeno_principe.domain.game_stats import (
    Achievement,
    LiveGame,
    LolParticipant,
    Mastery,
    Match,
)
from pequeno_principe.domain.lol_queues import RANKED_QUEUES
from pequeno_principe.infra.rank_mappers import map_ranks as map_game_ranks


def number(value):
    try:
        return max(0, int(value or 0))
    except TypeError, ValueError, OverflowError:
        return 0


def map_ranks(data):
    return map_game_ranks(data if isinstance(data, list) else [], RANKED_QUEUES.values())


def participant(p, duration=0):
    return LolParticipant(
        str(p.get("puuid") or ""),
        str(p.get("championName") or p.get("championId") or ""),
        p.get("win") is True,
        number(p.get("kills")),
        number(p.get("deaths")),
        number(p.get("assists")),
        number(p.get("totalMinionsKilled")) + number(p.get("neutralMinionsKilled")),
        number(p.get("totalDamageDealtToChampions")),
        number(p.get("visionScore")),
        number(duration),
        number(p.get("pentaKills")),
        number(p.get("quadraKills")),
        number(p.get("teamId")),
    )


def map_match(data, match_id):
    data = data if isinstance(data, dict) else {}
    info = data.get("info") if isinstance(data.get("info"), dict) else {}
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    players = info.get("participants") if isinstance(info.get("participants"), list) else []
    queue_id = info.get("queueId")
    queue_id = queue_id if type(queue_id) is int else None
    ended = number(info.get("gameEndTimestamp"))
    if not ended and number(info.get("gameStartTimestamp")) and number(info.get("gameDuration")):
        ended = number(info["gameStartTimestamp"]) + number(info["gameDuration"]) * 1000
    return Match(
        str(metadata.get("matchId") or match_id),
        tuple(participant(p, info.get("gameDuration")) for p in players if isinstance(p, dict)),
        RANKED_QUEUES.get(queue_id),
        queue_id,
        info.get("gameMode") if isinstance(info.get("gameMode"), str) else None,
        ended or None,
    )


def map_masteries(data):
    return (
        tuple(
            Mastery(
                number(p.get("championId")),
                number(p.get("championLevel")),
                number(p.get("championPoints")),
            )
            for p in data
            if isinstance(p, dict)
        )
        if isinstance(data, list)
        else ()
    )


def challenge_percentage(value, *, scale="fraction"):
    """Convert the assumed Riot fraction to percent; explicit scale supports percent inputs.

    The published schema does not specify the scale.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or scale not in ("fraction", "percent"):
        return None
    maximum = 1 if scale == "fraction" else 100
    return value * 100 / maximum if 0 <= value <= maximum else None


def map_achievements(data, configs):
    data = data if isinstance(data, dict) else {}
    entries = data.get("challenges") if isinstance(data.get("challenges"), list) else []
    result = []
    for entry in entries:
        if not isinstance(entry, dict) or "challengeId" not in entry:
            continue
        identifier = number(entry["challengeId"])
        config = configs.get(identifier, {})
        translations = config.get("localizedNames") or {}
        if not isinstance(translations, dict):
            translations = {}
        localized = translations.get("pt_BR") or translations.get("en_US") or {}
        if not isinstance(localized, dict):
            localized = {}
        result.append(
            Achievement(
                identifier,
                str(localized.get("name") or identifier),
                str(entry.get("level") or ""),
                localized.get("title") or None,
                challenge_percentage(entry.get("percentile")),
            )
        )
    return tuple(result)


def map_live_game(data):
    data = data if isinstance(data, dict) else {}
    players = data.get("participants") if isinstance(data.get("participants"), list) else []
    return LiveGame(
        number(data.get("gameId")),
        number(data.get("gameQueueConfigId")),
        tuple(participant(p) for p in players if isinstance(p, dict)),
        number(data.get("gameStartTime")) // 1000,
    )
