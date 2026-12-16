import pytest

from pequeno_principe.infra.openxbl import OpenXblProvider
from pequeno_principe.infra.request_budget import Priority, RequestBudget
from pequeno_principe.ports.achievements import PrivacyRestricted
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameUnauthorized,
    GameUnavailable,
)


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
    def __init__(self, *data):
        self.responses = iter(Response(item) for item in data)
        self.calls = 0

    def get(self, url, **kwargs):
        self.calls += 1
        self.last_headers = kwargs["headers"]
        return next(self.responses)


async def test_language_header():
    session = Session({"code": 200, "content": {}})
    provider = OpenXblProvider("fake", RequestBudget(), session=session)
    await provider.request("/account/123", Priority.ACHIEVEMENTS, "account")
    assert session.last_headers["Accept-Language"] == "pt-BR"
    assert session.last_headers["X-Authorization"] == "fake"


@pytest.mark.parametrize(
    "period, delay", [(12, 12), (None, 300), (0, 300), (float("inf"), 300), (5000, 3600)]
)
async def test_body_rate_limit_is_per_route_and_expires(period, delay):
    now = [0.0]

    def clock():
        return now[0]

    budget = RequestBudget(clock=clock)
    session = Session(
        {
            "content": {
                "version": 1,
                "currentRequests": 124,
                "maxRequests": 60,
                "periodInSeconds": period,
                "limitType": "Rate",
            },
            "code": 429,
        },
        {"content": {"ok": True}, "code": 200},
        {"content": {"ok": True}, "code": 200},
    )
    provider = OpenXblProvider("fake", budget, session=session, clock=clock)
    with pytest.raises(GameRateLimited, match="account: HTTP 429"):
        await provider.request("/account/123", Priority.ACHIEVEMENTS, "account")
    with pytest.raises(GameRateLimited, match="account: HTTP 429"):
        await provider.request("/account/456", Priority.ACHIEVEMENTS, "account")
    assert len(budget._requests) == 1
    assert session.calls == 1
    assert await provider.request("/other", Priority.ACHIEVEMENTS, "other") == {"ok": True}
    now[0] = delay
    assert await provider.request("/account/123", Priority.ACHIEVEMENTS, "account") == {"ok": True}
    assert session.calls == 3


@pytest.mark.parametrize(
    ("code", "player", "error"),
    [
        (401, False, GameUnauthorized),
        ("403", False, GameUnauthorized),
        (403, True, PrivacyRestricted),
        (404, True, GameNotFound),
        (500, False, GameUnavailable),
    ],
)
async def test_body_error_mapping(code, player, error):
    provider = OpenXblProvider(
        "fake", RequestBudget(), session=Session({"code": code, "content": {}})
    )
    with pytest.raises(error, match=f"account: HTTP {code}"):
        await provider.request("/account/123", Priority.ACHIEVEMENTS, "account", player=player)


@pytest.mark.parametrize("single", [True, False])
async def test_presence_single_object_and_list(single):
    presence = {
        "xuid": "123",
        "state": "Online",
        "devices": [{"titles": [{"name": "Jogo ficticio", "state": "Active"}]}],
    }
    content = presence if single else [presence]
    provider = OpenXblProvider(
        "fake", RequestBudget(), session=Session({"code": 200, "content": content})
    )
    assert await provider.presences(["123"]) == {"123": "Jogo ficticio"}
