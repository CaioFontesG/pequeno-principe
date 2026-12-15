import pytest

from pequeno_principe.domain.game_stats import GameLink, Queue, Rank, RatedRank, RatedTier, Tier
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.infra.riot import SlidingWindowLimiter, TftRiotSource
from pequeno_principe.ports.game_stats import GameRateLimited, GameUnavailable
from pequeno_principe.services.game_stats import GameLinkService, ServerRankingService


def test_rank_order():
    ranks = [Rank(Tier.GOLD, "IV", 99), Rank(Tier.GOLD, "III", 0), Rank(Tier.MASTER, None, 0)]
    assert ranks[1].compare(ranks[0]) == 1
    assert sorted(reversed(ranks), key=lambda rank: rank.sort_key) == ranks
    with pytest.raises(ValueError):
        Rank(Tier.MASTER, "I", 0)


async def test_limiter():
    now = [0.0]

    async def sleep(delay):
        now[0] += delay

    limiter = SlidingWindowLimiter(lambda: now[0], sleep)
    for _ in range(101):
        await limiter.acquire()
    assert now[0] == 120


class Response:
    def __init__(self, status, data=None, headers=None):
        self.status, self.data, self.headers = status, data, headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self, **kwargs):
        return self.data


class Session:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return next(self.responses)


async def test_http_retry_routing_and_parsing():
    delays = []
    now = [0.0]

    async def sleep(delay):
        delays.append(delay)
        now[0] += delay

    session = Session(
        Response(429, headers={"Retry-After": "4"}), Response(503), Response(200, {"puuid": "p"})
    )
    source = TftRiotSource(
        "secret", session=session, sleep=sleep, limiter=SlidingWindowLimiter(lambda: now[0], sleep)
    )
    assert await source.account("A B", "x/y", "euw1") == "p"
    assert delays == [4, 2]
    assert "europe.api.riotgames.com" in session.calls[0][0]
    assert "A%20B/x%2Fy" in session.calls[0][0]
    assert "secret" not in session.calls[0][0] and "secret" not in repr(source)
    session = Session(
        Response(
            200,
            {
                "info": {
                    "participants": [
                        {
                            "traits": [{"name": "x", "tier_current": 1}, {"name": "y"}],
                            "units": [
                                {
                                    "character_id": "TFT9_SLIME_Crab",
                                    "tier": 3,
                                    "name": "Caranguejo",
                                    "rarity": 1,
                                }
                            ],
                        }
                    ]
                }
            },
        )
    )
    match = await TftRiotSource("secret", session=session).match("id")
    assert match.participants[0].traits[0].name == "x"
    assert len(match.participants[0].traits) == 1
    assert match.participants[0].units[0].stars == 3
    assert match.participants[0].units[0].api_name == "TFT9_SLIME_Crab"


async def test_http_exhaustion():
    now = [0.0]

    async def sleep(delay):
        now[0] += delay

    for status, error in [(429, GameRateLimited), (503, GameUnavailable)]:
        source = TftRiotSource(
            "secret",
            session=Session(*[Response(status) for _ in range(3)]),
            sleep=sleep,
            limiter=SlidingWindowLimiter(lambda: now[0], sleep),
        )
        with pytest.raises(error):
            await source.match_ids("p")


async def test_repository(tmp_path):
    db = Database(tmp_path / "test.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteGameStats(db)
        link = GameLink(1, 2, "tft", "nome", "tag", "p")
        await repo.save_link(link)
        assert await repo.get_link(1, 2, "tft") == link
        assert await repo.get_link(2, 2, "tft") is None
        rank = Rank(Tier.GOLD, "I", 50)
        await repo.save_rank(link, Queue.RANKED_TFT, rank)
        assert await repo.get_rank(link, Queue.RANKED_TFT) == rank
        rated = RatedRank(RatedTier.BLUE, 2000)
        await repo.save_rank(link, Queue.RANKED_TFT_TURBO, rated)
        assert await repo.get_rank(link, Queue.RANKED_TFT_TURBO) == rated
        assert await repo.mark_match(link, "m")
        assert not await repo.mark_match(link, "m")
        assert await repo.latest_match(link) == "m"
        await repo.set_channel(1, "tft", 5)
        assert await repo.get_channel(1, "tft") == 5
        assert await repo.get_channel(2, "tft") is None
    finally:
        await db.close()


async def test_hyper_roll_rank():
    source = TftRiotSource(
        "secret",
        session=Session(
            Response(
                200,
                [
                    {
                        "queueType": "RANKED_TFT_TURBO",
                        "ratedTier": "PURPLE",
                        "ratedRating": 3500,
                    }
                ],
            )
        ),
    )
    rank = (await source.ranks("p"))[Queue.RANKED_TFT_TURBO]
    assert rank == RatedRank(RatedTier.PURPLE, 3500)
    assert rank.compare(RatedRank(RatedTier.BLUE, 4000)) > 0


async def test_retry_after_blocks_other_acquisitions():
    now = [0.0]
    delays = []

    async def sleep(delay):
        delays.append(delay)
        now[0] += delay

    limiter = SlidingWindowLimiter(lambda: now[0], sleep)
    source = TftRiotSource(
        "secret",
        session=Session(Response(429, headers={"Retry-After": "7"})),
        limiter=limiter,
        attempts=1,
    )
    with pytest.raises(GameRateLimited):
        await source.account("a", "b")
    await limiter.acquire()
    assert delays == [7]


async def test_link_unlink_and_server_ranking(tmp_path):
    class Resolver:
        async def account(self, name, tag, platform):
            return name

    db = Database(tmp_path / "links.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteGameStats(db)
        service = GameLinkService(Resolver(), repo, "tft")
        first = await service.link(1, 1, "first", "tag")
        second = await service.link(1, 2, "second", "tag")
        other = await service.link(2, 3, "other", "tag")
        await repo.save_rank(first, Queue.RANKED_TFT, Rank(Tier.GOLD, "I", 1))
        await repo.save_rank(second, Queue.RANKED_TFT, Rank(Tier.DIAMOND, "IV", 0))
        await repo.save_rank(other, Queue.RANKED_TFT, Rank(Tier.MASTER, None, 1))
        ranking = ServerRankingService(repo, "tft", Queue.RANKED_TFT)
        assert [link.user_id for link, _ in await ranking.ranking(1)] == [2, 1]
        await repo.mark_match(first, "match")
        assert await service.unlink(1, 1)
        first = await service.link(1, 1, "first", "tag")
        assert await repo.latest_match(first) is None
        assert await repo.get_rank(first, Queue.RANKED_TFT) is None
    finally:
        await db.close()
