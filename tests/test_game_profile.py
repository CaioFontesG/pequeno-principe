from pequeno_principe.domain.game_stats import (
    GameLink,
    Match,
    Participant,
    Queue,
    Rank,
    Tier,
    Trait,
)
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.services.game_profile import GameProfileService


async def test_profile_uses_saved_ranks_and_caches_history():
    link = GameLink(1, 2, "tft", "name", "tag", "player")

    class Repository:
        async def get_rank(self, link, queue):
            return Rank(Tier.GOLD, "II", 10) if queue == Queue.RANKED_TFT else None

    class History:
        calls = 0

        async def match_ids(self, puuid, platform):
            self.calls += 1
            return ["one", "two"]

        async def match(self, match_id, platform):
            placement = 1 if match_id == "one" else 6
            return Match(match_id, (Participant("player", placement, 8, (Trait("trait", 1, 2),)),))

    history = History()
    service = GameProfileService(Repository(), history, TtlCache(60, 128))
    profile = await service.profile(link)
    assert profile.placements == (1, 6)
    assert profile.average == 3.5
    assert profile.top_four_percent == 50
    assert profile.most_used_trait == "trait"
    assert profile.ranks[Queue.RANKED_TFT] == Rank(Tier.GOLD, "II", 10)
    assert await service.profile(link) == profile
    assert history.calls == 1
