import asyncio
from datetime import UTC

import aiohttp
import pytest

from pequeno_principe.domain.steam import parse_profile_reference
from pequeno_principe.infra.steam import SteamWebApiProvider
from pequeno_principe.infra.steam_mappers import map_achievement, map_profile
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameUnauthorized,
    GameUnavailable,
)
from pequeno_principe.ports.steam import SteamPrivateProfile


class Response:
    def __init__(self, status, data, headers=None):
        self.status, self.data, self.headers = status, data, headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self, **kwargs):
        return self.data


class Session:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class Limiter:
    def __init__(self):
        self.delays = []

    async def acquire(self):
        pass

    def defer(self, delay):
        self.delays.append(delay)


class FakeSteamSource:
    async def resolve_profile(self, reference):
        return reference

    async def profiles(self, steamids):
        return []

    async def recently_played(self, steamid):
        return []

    async def owned_games(self, steamid):
        return []

    async def steam_level(self, steamid):
        return 0

    async def achievements(self, steamid, appid):
        return []

    async def achievement_definitions(self, appid):
        return []

    async def global_percentages(self, appid):
        return {}


@pytest.mark.parametrize("kind", ["fake", "web_api"])
def test_source_contract(kind):
    if kind == "fake":
        source = FakeSteamSource()
    else:
        session = Session(
            Response(200, {"response": {"players": []}}),
            Response(200, {"response": {"total_count": 0}}),
            Response(200, {"response": {"game_count": 0}}),
            Response(200, {"response": {"player_level": 0}}),
            Response(200, {"playerstats": {"achievements": []}}),
            Response(200, {"game": {}}),
            Response(200, {"achievementpercentages": {"achievements": []}}),
        )
        source = SteamWebApiProvider("key", session=session, limiter=Limiter())
    steamid = "76561198000000000"
    assert run(source.resolve_profile(steamid)) == steamid
    assert run(source.profiles([steamid])) == []
    assert run(source.recently_played(steamid)) == []
    assert run(source.owned_games(steamid)) == []
    assert run(source.steam_level(steamid)) == 0
    assert run(source.achievements(steamid, 1)) == []
    assert run(source.achievement_definitions(1)) == []
    assert dict(run(source.global_percentages(1))) == {}


def run(coro):
    return asyncio.run(coro)


def test_cache_lru_and_expiry():
    now = [0]
    cache = TtlCache(10, 2, lambda: now[0])
    cache.put(1, "a")
    cache.put(2, "b")
    assert cache.get(1) == "a"
    cache.put(3, "c")
    assert cache.get(2) is None
    now[0] = 10
    assert cache.get(1) is None


def test_settings_steam(monkeypatch):
    from pequeno_principe.config import ConfigError, Settings

    monkeypatch.setenv("DISCORD_TOKEN", "token")
    monkeypatch.setenv("STEAM_API_KEY", "secret")
    monkeypatch.delenv("STEAM_DATA_SOURCE", raising=False)
    settings = Settings.from_env(load_file=False)
    assert settings.steam_data_source == "web_api"
    assert settings.steam_api_key == "secret"
    assert "secret" not in repr(settings)
    monkeypatch.setenv("STEAM_DATA_SOURCE", "invalid")
    with pytest.raises(ConfigError):
        Settings.from_env(load_file=False)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("76561198000000000", ("steamid", "76561198000000000")),
        ("someone", ("vanity", "someone")),
        ("https://www.steamcommunity.com/id/someone/?x=1", ("vanity", "someone")),
        ("/profiles/76561198000000000", ("steamid", "76561198000000000")),
    ],
)
def test_reference(value, expected):
    assert parse_profile_reference(value) == expected


@pytest.mark.parametrize("value", ["", "https://evil.com/id/name", "/profiles/123", "123"])
def test_invalid_reference(value):
    with pytest.raises(ValueError):
        parse_profile_reference(value)


def test_mappers():
    profile = map_profile({"steamid": "76561198000000000", "gameid": "9" * 200})
    assert profile.appid is None and not profile.public
    assert map_achievement({"apiname": "x", "unlocktime": 1}, 1).unlocktime.tzinfo == UTC
    with pytest.raises(GameUnavailable):
        map_profile({})


def test_endpoints_and_caches():
    now = [0]
    session = Session(
        Response(200, {"response": {"success": 1, "steamid": "76561198000000000"}}),
        Response(200, {"response": {"players": []}}),
        Response(200, {"response": {"players": []}}),
        Response(200, {"response": {"games": [{"appid": 1}]}}),
        Response(200, {"response": {"game_count": 0}}),
        Response(200, {"response": {"player_level": 4}}),
        Response(
            200,
            {
                "playerstats": {
                    "achievements": [
                        {"apiname": "a", "achieved": 1, "unlocktime": 1},
                        {"achieved": 0},
                    ]
                }
            },
        ),
        Response(200, {"game": {"availableGameStats": {"achievements": [{"name": "a"}]}}}),
        Response(
            200, {"achievementpercentages": {"achievements": [{"name": "a", "percent": "2.5"}]}}
        ),
        Response(200, {"game": {}}),
    )
    provider = SteamWebApiProvider(
        "secret", session=session, limiter=Limiter(), clock=lambda: now[0]
    )
    assert run(provider.resolve_profile("someone")) == "76561198000000000"
    assert run(provider.resolve_profile("76561198000000000")) == "76561198000000000"
    assert run(provider.profiles(["76561198000000000"] * 101)) == []
    assert len(session.calls[1][1]["params"]["steamids"].split(",")) == 100
    assert run(provider.recently_played("x"))[0].appid == 1
    assert run(provider.owned_games("x")) == []
    assert run(provider.steam_level("x")) == 4
    assert len(run(provider.achievements("x", 1))) == 1
    assert run(provider.achievements("x", 730)) == []
    assert run(provider.achievement_definitions(1))[0].apiname == "a"
    assert run(provider.achievement_definitions(1))[0].apiname == "a"
    assert run(provider.global_percentages(1))["a"] == 2.5
    assert run(provider.global_percentages(1))["a"] == 2.5
    assert "key" not in session.calls[-1][1]["params"]
    now[0] = 7 * 86400
    assert run(provider.achievement_definitions(1)) == []


@pytest.mark.parametrize(
    "status,data,error",
    [
        (403, {"playerstats": {"error": "Profile is not public"}}, SteamPrivateProfile),
        (403, {}, GameUnauthorized),
        (401, {}, GameUnauthorized),
        (500, {}, GameUnavailable),
    ],
)
def test_errors(status, data, error):
    provider = SteamWebApiProvider(
        "secret", session=Session(Response(status, data)), limiter=Limiter(), attempts=1
    )
    with pytest.raises(error):
        run(provider.achievements("x", 1))


def test_private_missing_and_rate_limit():
    limiter = Limiter()
    provider = SteamWebApiProvider(
        "secret",
        session=Session(
            Response(200, {"response": {}}),
            Response(200, {"response": {"success": 42}}),
            Response(429, {}, {"Retry-After": "3"}),
            Response(400, {"playerstats": {"error": "Requested app has no stats"}}),
        ),
        limiter=limiter,
        attempts=1,
    )
    with pytest.raises(SteamPrivateProfile):
        run(provider.owned_games("x"))
    with pytest.raises(GameNotFound):
        run(provider.resolve_profile("someone"))
    with pytest.raises(GameRateLimited):
        run(provider.steam_level("x"))
    assert limiter.delays == [3]
    assert run(provider.achievements("x", 1)) == []


@pytest.mark.parametrize("status", [400, 403])
def test_global_percentages_empty_error_is_cached(status):
    session = Session(Response(status, None))
    provider = SteamWebApiProvider("secret", session=session, limiter=Limiter())
    assert dict(run(provider.global_percentages(1))) == {}
    assert dict(run(provider.global_percentages(1))) == {}
    assert len(session.calls) == 1
    assert "key" not in session.calls[0][1]["params"]


def test_private_steam_level():
    provider = SteamWebApiProvider(
        "secret", session=Session(Response(200, {"response": {}})), limiter=Limiter()
    )
    with pytest.raises(SteamPrivateProfile):
        run(provider.steam_level("x"))


def test_secret_redacted(caplog):
    import traceback

    secret = "sensitive-steam-key"
    provider = SteamWebApiProvider(
        secret, session=Session(aiohttp.ClientError(secret)), limiter=Limiter()
    )
    with pytest.raises(GameUnavailable) as caught:
        run(provider.steam_level("x"))
    exc = caught.value
    assert exc.__context__ is None and exc.__cause__ is None
    assert (
        secret
        not in repr(provider)
        + str(exc)
        + repr(exc)
        + "".join(traceback.format_exception(exc))
        + caplog.text
    )
