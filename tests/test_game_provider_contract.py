import pytest

from pequeno_principe.domain.game_stats import Match, Participant, Queue, Rank, Tier
from pequeno_principe.infra.riot import TftRiotSource


class FakeProvider:
    async def account(self, name, tag, platform="br1"):
        return "p"

    async def ranks(self, puuid, platform="br1"):
        return {Queue.RANKED_TFT: Rank(Tier.GOLD, "II", 25)}

    async def match_ids(self, puuid, platform="br1"):
        return ["m"]

    async def match(self, match_id, platform="br1"):
        return Match("m", (Participant("p", 2, 8),), Queue.RANKED_TFT)


class Response:
    status = 200
    headers = {}

    def __init__(self, data):
        self.data = data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self, **kwargs):
        return self.data


class Session:
    def __init__(self):
        self.responses = iter(
            [
                {"puuid": "p"},
                [{"queueType": "RANKED_TFT", "tier": "GOLD", "rank": "II", "leaguePoints": 25}],
                ["m"],
                {
                    "metadata": {"match_id": "m"},
                    "info": {
                        "queue_id": 1100,
                        "participants": [{"puuid": "p", "placement": 2, "level": 8}],
                    },
                },
            ]
        )

    def get(self, *args, **kwargs):
        return Response(next(self.responses))


@pytest.fixture(params=["fake", "riot"])
def provider(request):
    if request.param == "fake":
        return FakeProvider()
    return TftRiotSource("test-key", session=Session())


async def test_provider_contract(provider):
    assert await provider.account("nome", "tag") == "p"
    assert await provider.ranks("p") == {Queue.RANKED_TFT: Rank(Tier.GOLD, "II", 25)}
    assert await provider.match_ids("p") == ["m"]
    assert await provider.match("m") == Match("m", (Participant("p", 2, 8),), Queue.RANKED_TFT)
