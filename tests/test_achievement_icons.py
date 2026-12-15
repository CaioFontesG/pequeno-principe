from datetime import UTC, datetime, timedelta

import pytest

from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    GameProgress,
    LinkedPlayer,
    UnlockedAchievement,
    https_url,
)
from pequeno_principe.domain.steam import SteamAchievement
from pequeno_principe.infra.achievements import SQLiteAchievements
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.openxbl_mappers import achievement
from pequeno_principe.infra.steam_achievements import SteamAchievementProvider
from pequeno_principe.infra.steam_mappers import map_definition
from pequeno_principe.services.achievement_collector import AchievementCollector

NOW = datetime(2026, 1, 1, tzinfo=UTC)
ICON = "https://images.example/icon?url=abc"


@pytest.mark.parametrize(
    "value",
    [
        None,
        1,
        "http://example.com",
        "https://",
        "https://a b",
        "https://a\n",
        "https://a/" + "x" * 2040,
        "https://[broken",
    ],
)
def test_invalid_urls(value):
    assert https_url(value) is None


@pytest.mark.parametrize(
    ("assets", "expected"),
    [
        ([{"type": "Icon", "url": ICON}], ICON),
        ([{"type": "Icon", "url": "http://example.com/icon"}], None),
        ([{"type": "Banner", "url": ICON}], None),
        ({"type": "Icon", "url": ICON}, None),
        ([None, {"type": "Icon", "url": "http://bad"}, {"type": "Icon", "url": ICON}], ICON),
    ],
)
def test_xbox_icon(assets, expected, caplog):
    item = {
        "id": "1",
        "name": "Win",
        "rewards": [],
        "rarity": {"currentPercentage": 2},
        "progression": {"timeUnlocked": NOW.isoformat()},
        "mediaAssets": assets,
    }
    assert achievement(item, "2").icon_url == expected
    assert not caplog.records


@pytest.mark.asyncio
async def test_steam_color_icon():
    class Source:
        async def achievements(self, player_id, appid):
            return [SteamAchievement(appid, "win", NOW), SteamAchievement(appid, "bad", NOW)]

        async def achievement_definitions(self, appid):
            return [
                map_definition(
                    {"name": "win", "icon": ICON, "icongray": "https://example.com/gray"}
                ),
                map_definition({"name": "bad", "icon": "http://example.com", "icongray": ICON}),
            ]

        async def global_percentages(self, appid):
            return {}

    items = await SteamAchievementProvider(Source()).achievements("player", "1")
    assert [item.icon_url for item in items] == [ICON, None]


@pytest.mark.asyncio
async def test_collector_and_sqlite_round_trip(tmp_path):
    db = Database(tmp_path / "icons.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteAchievements(db)
        player = LinkedPlayer(1, 2, "xbox", "player", "Player", NOW)
        await repo.save_link(player)
        await repo.set_state(player, True, False, None)

        class Provider:
            async def recent_games(self, player_id):
                return [GameProgress("1", "Game", 1, 2, None, None, NOW + timedelta(hours=1))]

            async def achievements(self, player_id, title_id):
                return [
                    UnlockedAchievement(
                        "win", title_id, "Game", "Win", 10, None, NOW + timedelta(hours=1), ICON
                    )
                ]

        await AchievementCollector(Provider(), repo, None, milestones=()).collect(player)
        old = AchievementEvent(AchievementKind.ACHIEVEMENT, player, "old", NOW)
        await repo.insert_event(old)
        events = {event.key: event for event in await repo.pending("xbox")}
        assert events["ach:1:win"].icon_url == ICON
        assert events["old"].icon_url is None
    finally:
        await db.close()
