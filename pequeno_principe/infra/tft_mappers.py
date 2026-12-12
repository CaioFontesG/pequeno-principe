from pequeno_principe.domain.game_stats import (
    Match,
    Participant,
    Queue,
    Rank,
    RatedRank,
    RatedTier,
    Tier,
    Trait,
    Unit,
)

# Riot's TFT queue identifiers. Unknown and non-ranked queues are ignored.
RANKED_QUEUES = {
    1100: Queue.RANKED_TFT,
    1130: Queue.RANKED_TFT_TURBO,
    1160: Queue.RANKED_TFT_DOUBLE_UP,
}


def map_ranks(data: list[dict]) -> dict[Queue, Rank | RatedRank]:
    result = {}
    for item in data or []:
        try:
            queue = Queue(item["queueType"])
            if queue not in RANKED_QUEUES.values():
                continue
            if queue == Queue.RANKED_TFT_TURBO:
                result[queue] = RatedRank(RatedTier(item["ratedTier"]), int(item["ratedRating"]))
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
    )
