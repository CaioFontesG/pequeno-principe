from pequeno_principe.domain.game_stats import Queue, Rank, RatedRank, RatedTier, Tier


def map_ranks(data, queues):
    result = {}
    for item in data:
        try:
            queue = Queue(item["queueType"])
            if queue not in queues:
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
