import asyncio

import pytest
from achievement_provider_contract import (
    assert_achievement_provider_contract,
    assert_presence_provider_contract,
)
from test_steam_source import Limiter, Response, Session

from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.infra.steam import SteamWebApiProvider
from pequeno_principe.infra.steam_achievements import SteamAchievementProvider
from pequeno_principe.ports.achievements import PrivacyRestricted
from pequeno_principe.ports.game_stats import GameNotFound
from pequeno_principe.ports.steam import SteamPrivateProfile

PLAYER = "76561198000000000"
PROFILE = {"steamid": PLAYER, "personaname": "Pessoa", "gameextrainfo": "Jogo"}
UNLOCKED = {
    "playerstats": {
        "gameName": "Jogo",
        "achievements": [
            {"apiname": "a", "achieved": 1, "unlocktime": 0},
            {"apiname": "b", "achieved": 1, "unlocktime": 1},
        ],
    }
}
SCHEMA = {
    "game": {
        "availableGameStats": {
            "achievements": [
                {"name": "a", "displayName": "Primeira"},
                {"name": "b"},
            ]
        }
    }
}
PERCENTAGES = {
    "achievementpercentages": {
        "achievements": [
            {"name": "a", "percent": 0.5},
            {"name": "b", "percent": 4},
        ]
    }
}


def make_provider(*responses):
    session = Session(*(Response(200, response) for response in responses))
    return SteamAchievementProvider(
        SteamWebApiProvider("key", session=session, limiter=Limiter())
    ), session


def run(coro):
    return asyncio.run(coro)


def test_contract_and_mapping():
    provider, _ = make_provider(
        {"response": {"players": [PROFILE]}},
        {"response": {"players": [PROFILE]}},
        {"response": {"player_level": 10}},
        {
            "response": {
                "total_count": 2,
                "games": [
                    {"appid": 730, "name": "CS2"},
                    {"appid": 1, "name": "Jogo"},
                ],
            }
        },
        UNLOCKED,
        SCHEMA,
        UNLOCKED,
        PERCENTAGES,
        {"response": {"players": [PROFILE]}},
    )
    run(assert_achievement_provider_contract(provider, name=PLAYER, player_id=PLAYER, title_id="1"))
    run(assert_presence_provider_contract(provider, [PLAYER, "missing"]))
    games_provider, _ = make_provider(
        {"response": {"total_count": 1, "games": [{"appid": 1, "name": "Jogo"}]}},
        UNLOCKED,
        SCHEMA,
    )
    games = run(games_provider.recent_games(PLAYER))
    assert len(games) == 1 and games[0].completed
    assert games[0].cover_url == "https://cdn.cloudflare.steamstatic.com/steam/apps/1/header.jpg"
    achievements_provider, _ = make_provider(UNLOCKED, SCHEMA, PERCENTAGES)
    items = run(achievements_provider.achievements(PLAYER, "1"))
    assert [(item.name, item.rarity) for item in items] == [
        ("Primeira", Rarity.LEGENDARY),
        ("b", Rarity.RARE),
    ]
    assert items[0].unlocked_at is None and items[1].unlocked_at is not None
    assert items[0].title_name == "Jogo"


def test_privacy_and_missing():
    provider, _ = make_provider({"response": {}})
    with pytest.raises(PrivacyRestricted):
        run(provider.recent_games(PLAYER))
    assert isinstance(SteamPrivateProfile(), PrivacyRestricted)
    provider, _ = make_provider({"response": {"players": [PROFILE]}}, {"response": {}})
    assert run(provider.profile(PLAYER)).score is None
    provider, _ = make_provider({"response": {"players": []}})
    with pytest.raises(GameNotFound):
        run(provider.resolve(PLAYER))
    with pytest.raises(GameNotFound):
        run(provider.resolve("!"))


def test_empty_and_ignored_do_not_fetch_extra():
    provider, session = make_provider({"playerstats": {"achievements": []}})
    assert run(provider.presences([])) == {}
    assert run(provider.achievements(PLAYER, "730")) == []
    assert run(provider.achievements(PLAYER, "invalid")) == []
    assert run(provider.achievements(PLAYER, "1")) == []
    assert len(session.calls) == 1
