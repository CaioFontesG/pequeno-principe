from pequeno_principe.domain.game_stats import (
    Achievement,
    LiveGame,
    LolParticipant,
    Mastery,
    Match,
    Queue,
    Rank,
    Tier,
)

QUEUES = {420: Queue.RANKED_SOLO_5x5, 440: Queue.RANKED_FLEX_SR}


def number(value):
    try:
        return max(0, int(value or 0))
    except TypeError, ValueError, OverflowError:
        return 0


def map_ranks(data):
    result = {}
    for item in data if isinstance(data, list) else []:
        try:
            queue = Queue(item["queueType"])
            if queue not in QUEUES.values():
                continue
            tier = Tier(item["tier"])
            division = (
                None
                if tier in (Tier.MASTER, Tier.GRANDMASTER, Tier.CHALLENGER)
                else item.get("rank")
            )
            result[queue] = Rank(tier, division, int(item.get("leaguePoints", 0)))
        except KeyError, TypeError, ValueError:
            continue
    return result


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
    return Match(
        str(metadata.get("matchId") or match_id),
        tuple(participant(p, info.get("gameDuration")) for p in players if isinstance(p, dict)),
        QUEUES.get(info.get("queueId")),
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
