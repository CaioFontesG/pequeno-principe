from pequeno_principe.domain.game_stats import (
    Match,
    Participant,
    Queue,
    Rank,
    RatedRank,
    Trait,
    Unit,
)
from pequeno_principe.infra.rank_mappers import map_ranks as map_game_ranks

# Riot's TFT queue identifiers. Unknown and non-ranked queues are ignored.
RANKED_QUEUES = {
    1100: Queue.RANKED_TFT,
    1130: Queue.RANKED_TFT_TURBO,
    1160: Queue.RANKED_TFT_DOUBLE_UP,
}


def map_ranks(data: list[dict]) -> dict[Queue, Rank | RatedRank]:
    return map_game_ranks(data or [], RANKED_QUEUES.values())


def map_match(data: dict, match_id: str) -> Match:
    info = data.get("info") or {}
    participants = []
    for p in info.get("participants", []):
        traits = tuple(
            Trait(t.get("name", ""), t.get("tier_current", 0), t.get("num_units", 0))
            for t in p.get("traits", [])
            if t.get("tier_current", 0) > 0
        )
        units = tuple(Unit(u.get("character_id", ""), u.get("tier", 0)) for u in p.get("units", []))
        participants.append(
            Participant(
                p.get("puuid", ""),
                p.get("placement"),
                p.get("level"),
                traits,
                units,
                tuple(p.get("augments", [])),
            )
        )
    return Match(
        (data.get("metadata") or {}).get("match_id", match_id),
        tuple(participants),
        RANKED_QUEUES.get(info.get("queue_id")),
        ended_at_ms=info.get("game_datetime") if type(info.get("game_datetime")) is int else None,
        duration=(
            int(info["game_length"])
            if type(info.get("game_length")) in (int, float) and 0 < info["game_length"] < 86400
            else None
        ),
    )
