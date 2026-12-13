import pytest

from pequeno_principe.config import ConfigError, Settings
from pequeno_principe.domain.game_stats import Achievement, Mastery, Queue, Rank, Tier
from pequeno_principe.infra.lol_mappers import map_match, map_ranks
from pequeno_principe.infra.riot import TftRiotSource
from pequeno_principe.infra.riot_lol import RiotApiLolProvider


class Response:
    headers = {}

    def __init__(self, data, status=200):
        self.data, self.status = data, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self, **kwargs):
        return self.data


class Session:
    def __init__(self):
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        if "/accounts/" in url:
            return Response({"puuid": "lol-p"})
        if "/entries/" in url:
            return Response(
                [{"queueType": "RANKED_SOLO_5x5", "tier": "GOLD", "rank": "II", "leaguePoints": 25}]
            )
        if "/ids?" in url:
            return Response(["m"])
        if "/matches/m" in url:
            return Response(
                {
                    "metadata": {"matchId": "m"},
                    "info": {
                        "queueId": 420,
                        "participants": [{"puuid": "lol-p", "championName": "Ahri", "win": True}],
                    },
                }
            )
        if "/champion-masteries/" in url:
            return Response([{"championId": 103, "championLevel": 7, "championPoints": 100}])
        if "/player-data/" in url:
            return Response({"challenges": [{"challengeId": 1, "level": "GOLD"}]})
        if "/challenges/config" in url:
            return Response(
                [{"id": 1, "localizedNames": {"pt_BR": {"name": "Nome", "title": "Título"}}}]
            )
        return Response(None, 404)


class Fake:
    async def account(self, name, tag, platform="br1"):
        return "lol-p"

    async def ranks(self, puuid, platform="br1"):
        return {Queue.RANKED_SOLO_5x5: Rank(Tier.GOLD, "II", 25)}

    async def match_ids(self, puuid, platform="br1"):
        return ["m"]

    async def match(self, match_id, platform="br1"):
        return map_match(
            {
                "info": {
                    "queueId": 420,
                    "participants": [{"puuid": "lol-p", "championName": "Ahri", "win": True}],
                }
            },
            match_id,
        )

    async def masteries(self, puuid, platform="br1"):
        return (Mastery(103, 7, 100),)

    async def achievements(self, puuid, platform="br1"):
        return (Achievement(1, "Nome", "GOLD", "Título"),)

    async def live_game(self, puuid, platform="br1"):
        return None


async def test_account_uses_platform_region():
    session = Session()
    provider = RiotApiLolProvider("test", session=session)
    assert await provider.account("nome", "tag", "euw1") == "lol-p"
    assert "europe.api.riotgames.com" in session.urls[0]


@pytest.fixture(params=["fake", "riot"])
def provider(request):
    return Fake() if request.param == "fake" else RiotApiLolProvider("test", session=Session())


async def test_contract(provider):
    assert await provider.account("nome", "tag") == "lol-p"
    assert await provider.ranks("lol-p") == {Queue.RANKED_SOLO_5x5: Rank(Tier.GOLD, "II", 25)}
    assert await provider.match_ids("lol-p") == ["m"]
    match = await provider.match("m")
    assert match.queue == Queue.RANKED_SOLO_5x5
    assert match.participants[0].champion == "Ahri"
    assert match.participants[0].win
    assert await provider.masteries("lol-p") == (Mastery(103, 7, 100),)
    assert await provider.achievements("lol-p") == (Achievement(1, "Nome", "GOLD", "Título"),)
    assert await provider.live_game("lol-p") is None


async def test_routes_cache_and_independent_limiters():
    session = Session()
    source = RiotApiLolProvider("lol", session=session)
    tft = TftRiotSource("tft", session=session)
    assert source._limiter is not tft._limiter
    await source.match_ids("p", "euw1")
    assert all("europe.api.riotgames.com" in url for url in session.urls)
    assert session.urls[0].endswith("?queue=420")
    assert session.urls[1].endswith("?queue=440")
    await source.achievements("p")
    await source.achievements("p")
    assert sum("/challenges/config" in url for url in session.urls) == 1


async def test_masteries_uses_complete_list_endpoint():
    session = Session()
    source = RiotApiLolProvider("test", session=session)
    await source.masteries("p/uuid")
    assert session.urls[-1].endswith(
        "/lol/champion-mastery/v4/champion-masteries/by-puuid/p%2Fuuid"
    )


async def test_match_ids_merge_queues_before_sorting_and_limiting():
    source = RiotApiLolProvider("test", session=Session())

    async def request(region, path):
        if path.endswith("queue=420"):
            return ["BR1_100", "BR1_90", "BR1_80", "BR1_70"]
        return ["BR1_110", "BR1_95", "BR1_85", "BR1_80"]

    source._request = request
    assert await source.match_ids("p") == ["BR1_110", "BR1_100", "BR1_95", "BR1_90", "BR1_85"]


def test_mapping_and_queue_isolation():
    match = map_match(
        {
            "info": {
                "queueId": 440,
                "gameDuration": 1200,
                "participants": [
                    None,
                    {
                        "puuid": "p",
                        "kills": 4,
                        "deaths": 2,
                        "assists": 8,
                        "totalMinionsKilled": 90,
                        "neutralMinionsKilled": 10,
                        "totalDamageDealtToChampions": 5000,
                        "visionScore": 20,
                        "pentaKills": 1,
                        "quadraKills": 2,
                        "teamId": 100,
                    },
                ],
            }
        },
        "x",
    )
    p = match.participants[0]
    assert (p.cs, p.damage, p.vision_score, p.duration, p.pentakills, p.quadrakills, p.team) == (
        100,
        5000,
        20,
        1200,
        1,
        2,
        100,
    )
    assert match.queue == Queue.RANKED_FLEX_SR
    assert map_ranks([{"queueType": "RANKED_TFT", "tier": "GOLD", "rank": "II"}]) == {}


def test_lol_config_is_independent(monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "test")
    monkeypatch.setenv("RIOT_API_KEY", "tft-test")
    monkeypatch.delenv("RIOT_TFT_API_KEY", raising=False)
    monkeypatch.delenv("RIOT_LOL_API_KEY", raising=False)
    settings = Settings.from_env(load_file=False)
    assert settings.riot_api_key == "tft-test"
    assert settings.riot_lol_api_key is None
    monkeypatch.setenv("LOL_DATA_SOURCE", "unknown")
    with pytest.raises(ConfigError, match="LOL_DATA_SOURCE"):
        Settings.from_env(load_file=False)
