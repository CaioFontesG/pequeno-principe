from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    GameProgress,
    LinkedPlayer,
    UnlockedAchievement,
)
from pequeno_principe.domain.images import https_url
from pequeno_principe.domain.steam import SteamAchievement
from pequeno_principe.infra.achievements import SQLiteAchievements
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.openxbl_mappers import achievement, game
from pequeno_principe.infra.steam_achievements import SteamAchievementProvider
from pequeno_principe.infra.steam_mappers import map_definition
from pequeno_principe.services.achievement_collector import AchievementCollector
from pequeno_principe.services.image_resolver import FallbackImageResolver
from pequeno_principe.services.image_sources import (
    AchievementIconSource,
    RememberedTitleImageSource,
    TitleCoverSource,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
ICON = "https://images.example/icon?url=abc"
COVER = "https://images.example/cover"


@pytest.mark.parametrize("value,expected", [(COVER, COVER), ("http://invalid", None), (None, None)])
def test_xbox_cover(value, expected, caplog):
    item = {
        "titleId": "1",
        "name": "Game",
        "displayImage": value,
        "achievement": {
            "currentAchievements": 0,
            "totalAchievements": 1,
            "currentGamerscore": 0,
            "totalGamerscore": 10,
        },
        "titleHistory": {"lastTimePlayed": NOW.isoformat()},
    }
    assert game(item).cover_url == expected
    assert not caplog.records


@pytest.mark.asyncio
async def test_resolver_fallbacks():
    calls = []

    class Source:
        def __init__(self, value):
            self.value = value

        async def image_for(self, achievement, title):
            calls.append(self.value)
            if isinstance(self.value, Exception):
                raise self.value
            return self.value

    title = GameProgress("1", "Game", 0, 1, None, None, None)
    error = ValueError("unavailable")
    resolver = FallbackImageResolver(
        [Source("http://bad"), Source(error), Source(COVER), Source(ICON)]
    )
    assert await resolver.resolve(None, title) == COVER
    assert calls == ["http://bad", error, COVER]
    assert (
        await FallbackImageResolver([Source(None), Source("http://bad")]).resolve(None, title)
        is None
    )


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


@pytest.mark.parametrize("secret", [True, False])
def test_xbox_description(secret):
    item = {"id": "1", "description": "  " + "a" * 310 + "  ", "isSecret": secret}
    assert achievement(item, "2").description == "a" * 300
    assert (
        achievement(
            {"id": "1", "isSecret": secret, "lockedDescription": "segredo"}, "2"
        ).description
        is None
    )


@pytest.mark.asyncio
async def test_steam_color_icon():
    class Source:
        async def achievements(self, player_id, appid):
            return [SteamAchievement(appid, "win", NOW), SteamAchievement(appid, "bad", NOW)]

        async def achievement_definitions(self, appid):
            return [
                map_definition(
                    {
                        "name": "win",
                        "icon": ICON,
                        "icongray": "https://example.com/gray",
                        "description": "  Vitória  ",
                    }
                ),
                map_definition({"name": "bad", "icon": "http://example.com", "icongray": ICON}),
            ]

        async def global_percentages(self, appid):
            return {}

    items = await SteamAchievementProvider(Source()).achievements("player", "1")
    assert [item.icon_url for item in items] == [ICON, None]
    assert [item.description for item in items] == ["Vitória", None]


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["xbox", "steam"])
@pytest.mark.parametrize("cover,expected", [(COVER, COVER), ("http://invalid", None)])
async def test_collector_and_sqlite_round_trip(tmp_path, platform, cover, expected):
    db = Database(tmp_path / "icons.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteAchievements(db)
        player = LinkedPlayer(1, 2, platform, "player", "Player", NOW)
        await repo.save_link(player)
        await repo.set_state(player, True, False, None)

        class Provider:
            async def recent_games(self, player_id):
                return [
                    GameProgress("1", "Game", 1, 2, None, None, NOW + timedelta(hours=1), cover)
                ]

            async def achievements(self, player_id, title_id):
                return [
                    UnlockedAchievement(
                        "win",
                        title_id,
                        "Game",
                        "Win",
                        10,
                        None,
                        NOW + timedelta(hours=1),
                        ICON,
                        "Vitória",
                    )
                ]

        await AchievementCollector(Provider(), repo, None, milestones=()).collect(player)
        old = AchievementEvent(AchievementKind.ACHIEVEMENT, player, "old", NOW)
        await repo.insert_event(old)
        events = {event.key: event for event in await repo.pending(platform)}
        assert events["ach:1:win"].image_url == ICON
        assert events["ach:1:win"].cover_url == expected
        assert events["ach:1:win"].description == "Vitória"
        assert events["old"].description is None
        assert events["old"].image_url is None
        assert events["old"].cover_url is None
        assert await repo.last_image(platform, "1") == ICON
        assert await repo.last_image("other", "1") is None
        assert await repo.last_image(platform, "other") is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_event_from_before_cover_migration(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    from pequeno_principe.infra import database

    for path in (Path(database.__file__).parent / "migrations").glob("*.sql"):
        if path.name < "040_":
            (migrations / path.name).write_bytes(path.read_bytes())
    db = Database(tmp_path / "old.db")
    await db.open()
    try:
        await db.migrate(migrations)
        player = LinkedPlayer(1, 2, "xbox", "player", "Player", NOW)
        repo = SQLiteAchievements(db)
        await repo.save_link(player)
        async with db.transaction() as connection:
            await connection.execute(
                "INSERT INTO achievement_events "
                "(guild_id,user_id,platform,key,kind,occurred_at,image_url) "
                "VALUES (?,?,?,?,?,?,?)",
                (1, 2, "xbox", "old", "achievement", NOW.isoformat(), ICON),
            )
        await db.migrate()
        await db.migrate()
        event = (await repo.pending("xbox"))[0]
        assert event.image_url == ICON
        assert event.cover_url is None
        assert event.description is None
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("cover,expected", [(COVER, COVER), ("http://invalid", None)])
async def test_collector_resolves_cover_memory_and_completion(tmp_path, cover, expected):
    db = Database(tmp_path / "images.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteAchievements(db)
        player = LinkedPlayer(1, 2, "xbox", "player", "Player", NOW)
        await repo.save_link(player)
        await repo.set_state(player, True, False, None)
        await repo.insert_event(
            AchievementEvent(
                AchievementKind.ACHIEVEMENT, player, "previous", NOW, "2", "Other", image_url=ICON
            )
        )

        class Provider:
            async def recent_games(self, player_id):
                return [
                    GameProgress("1", "Game", 1, 1, None, None, NOW + timedelta(hours=1), cover),
                    GameProgress("2", "Other", 1, 2, None, None, NOW + timedelta(hours=1)),
                ]

            async def achievements(self, player_id, title_id):
                return [
                    UnlockedAchievement(
                        "win", title_id, "Game", "Win", 10, None, NOW + timedelta(hours=1)
                    )
                ]

        images = FallbackImageResolver(
            [AchievementIconSource(), TitleCoverSource(), RememberedTitleImageSource(repo, "xbox")]
        )
        clock = type("Clock", (), {"now": lambda self: NOW + timedelta(hours=2)})()
        await AchievementCollector(Provider(), repo, clock, milestones=(), images=images).collect(
            player
        )
        events = {event.key: event for event in await repo.pending("xbox")}
        assert events["ach:1:win"].image_url == expected
        assert events["complete:1"].image_url == expected
        assert events["ach:1:win"].cover_url == expected
        assert events["complete:1"].cover_url == expected
        assert events["ach:2:win"].image_url == ICON
        assert await repo.last_image("xbox", "1") == expected
    finally:
        await db.close()
