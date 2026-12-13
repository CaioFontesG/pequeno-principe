from datetime import UTC, datetime, timedelta

import pytest
from achievement_provider_contract import (
    assert_achievement_provider_contract,
    assert_presence_provider_contract,
)

from pequeno_principe.domain.achievements import (
    GameProgress,
    PlayerAccount,
    PlayerProfile,
    UnlockedAchievement,
)
from pequeno_principe.infra import openxbl_mappers as maps
from pequeno_principe.infra.achievements import SQLiteAchievements
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.openxbl import OpenXblProvider
from pequeno_principe.infra.request_budget import RequestBudget
from pequeno_principe.ports.achievements import AmbiguousPlayer, PrivacyRestricted
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameUnauthorized,
    GameUnavailable,
)
from pequeno_principe.services.achievement_collector import AchievementCollector
from pequeno_principe.services.achievement_links import AchievementLinks


class Response:
    def __init__(self, data, status=200, headers=None):
        self.data, self.status, self.headers = data, status, headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self, **kwargs):
        return self.data


class Session:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs, "GET"))
        return self.responses.pop(0)

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs, "POST"))
        return self.responses.pop(0)


@pytest.fixture
def search_people():
    return [
        {
            "xuid": "1",
            "gamertag": "Astro Antigo",
            "modernGamertag": "Astro",
            "modernGamertagSuffix": "1234",
            "uniqueModernGamertag": "Astro#1234",
        },
        {
            "xuid": "2",
            "gamertag": "Outra Conta",
            "modernGamertag": "Astro",
            "modernGamertagSuffix": "5678",
        },
        {"xuid": None, "gamertag": ["Astro"]},
        {"xuid": "3", "gamertag": None, "modernGamertag": {}, "uniqueModernGamertag": []},
    ]


@pytest.mark.parametrize(
    ("typed", "player_id", "display", "query"),
    [
        (" Astro # 12 34 ", "1", "Astro#1234", "Astro%20%23%2012%2034"),
        ("astro 1234", "1", "Astro#1234", "astro%201234"),
        ("astro#5678", "2", "Astro#5678", "astro%235678"),
        ("astro antigo", "1", "Astro#1234", "astro%20antigo"),
    ],
)
async def test_resolve_modern_and_classic(search_people, typed, player_id, display, query):
    session = Session([Response({"people": search_people})])
    provider = OpenXblProvider("secret", RequestBudget(), session=session)
    assert await provider.resolve(typed) == PlayerAccount("xbox", player_id, display)
    assert session.calls[0][0] == "https://api.xbl.io/v2/search/" + query


async def test_resolve_ambiguity_precedence_and_deduplication(search_people):
    async def resolve(people, name):
        provider = OpenXblProvider(
            "secret", RequestBudget(), session=Session([Response({"people": people})])
        )
        return await provider.resolve(name)

    with pytest.raises(AmbiguousPlayer):
        await resolve(search_people, "Astro")
    assert (await resolve([search_people[0], search_people[0]], "Astro")).player_id == "1"
    assert (await resolve([search_people[0]], "Astro")).name == "Astro#1234"
    classic = {"xuid": "4", "gamertag": "Astro"}
    assert (await resolve(search_people + [classic], "Astro")).player_id == "4"
    with pytest.raises(AmbiguousPlayer):
        await resolve([classic, {"xuid": "5", "gamertag": "Astro"}], "Astro")
    with pytest.raises(AmbiguousPlayer):
        await resolve([search_people[0], {**search_people[0], "xuid": "5"}], "Astro#1234")
    with pytest.raises(GameNotFound) as caught:
        await resolve(search_people, "Inexistente")
    assert type(caught.value) is GameNotFound


async def test_resolved_name_is_stored(tmp_path, search_people):
    db = Database(tmp_path / "xbox.sqlite")
    await db.open()
    await db.migrate()
    try:
        provider = OpenXblProvider(
            "secret", RequestBudget(), session=Session([Response({"people": search_people})])
        )

        class Collector:
            async def collect(self, player):
                return False

        links = AchievementLinks(provider, SQLiteAchievements(db), Collector(), Clock())
        await links.link(1, 2, "Astro#1234")
        assert (await links.get_link(1, 2, "xbox")).name == "Astro#1234"
    finally:
        await db.close()


async def test_provider_operation_urls_and_methods():
    session = Session(
        [
            Response(x)
            for x in (
                {"people": [{"xuid": "1", "gamertag": "User"}]},
                {"profileUsers": [{}]},
                {"titles": []},
                {"achievements": []},
                [],
                [],
                {"Products": []},
            )
        ]
    )
    provider = OpenXblProvider("secret", RequestBudget(), session=session)
    await provider.resolve("User")
    await provider.profile("1")
    await provider.recent_games("1")
    await provider.achievements("1", "2")
    await provider.presences(["1"])
    await provider.catalog()
    await provider.names(["3"])
    assert [(url, method) for url, _, method in session.calls] == [
        ("https://api.xbl.io/v2/search/User", "GET"),
        ("https://api.xbl.io/v2/account/1", "GET"),
        ("https://api.xbl.io/v2/player/titleHistory/1", "GET"),
        ("https://api.xbl.io/v2/achievements/player/1/2", "GET"),
        ("https://api.xbl.io/v2/1/presence", "GET"),
        ("https://api.xbl.io/v2/gamepass/all", "GET"),
        ("https://api.xbl.io/v2/marketplace/details", "POST"),
    ]


@pytest.mark.parametrize(
    ("operation", "args", "route"),
    [
        ("resolve", ("secret-tag",), "search"),
        ("profile", ("secret-id",), "account"),
        ("recent_games", ("secret-id",), "titleHistory"),
        ("achievements", ("secret-id", "secret-title"), "achievements"),
        ("presences", (["secret-id"],), "presence"),
        ("catalog", (), "gamepass/all"),
        ("names", (["secret-product"],), "marketplace/details"),
    ],
)
async def test_provider_error_contains_only_route_and_status(operation, args, route):
    provider = OpenXblProvider("secret-key", RequestBudget(), session=Session([Response({}, 404)]))
    with pytest.raises(GameNotFound) as caught:
        await getattr(provider, operation)(*args)
    assert str(caught.value) == f"{route}: HTTP 404"


@pytest.mark.asyncio
async def test_provider_contract_and_envelope():
    session = Session(
        [
            Response({"content": {"people": [{"xuid": "1", "gamertag": "User"}]}, "code": 200}),
            Response(
                {
                    "profileUsers": [
                        {
                            "settings": [
                                {"id": "Gamertag", "value": "User"},
                                {"id": "Gamerscore", "value": "100"},
                            ]
                        }
                    ]
                }
            ),
            Response({"titles": [{"titleId": "2", "name": "Game", "achievement": {}}]}),
            Response(
                {
                    "achievements": [
                        {
                            "id": "3",
                            "name": "Win",
                            "progressState": "Achieved",
                            "progression": {"timeUnlocked": "2025-01-01T00:00:00.1234567Z"},
                        }
                    ]
                }
            ),
            Response([]),
        ]
    )
    provider = OpenXblProvider("secret", RequestBudget(), session=session)
    await assert_achievement_provider_contract(provider, name="User", player_id="1", title_id="2")
    await assert_presence_provider_contract(provider, ["1"])


@pytest.mark.asyncio
async def test_catalog_and_names_chunked():
    ids = [str(i) for i in range(21)]
    session = Session(
        [
            Response([{"id": i} for i in ids] + [{"siglId": "header", "id": "ignored"}]),
            Response({"Products": []}),
            Response({"Products": []}),
        ]
    )
    provider = OpenXblProvider("secret", RequestBudget(), session=session)
    assert await provider.catalog() == ids
    assert len(session.calls) == 1
    assert await provider.names(ids) == []
    assert len(session.calls) == 3
    assert session.calls[1][1]["json"]["products"] == ",".join(ids[:20])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "player", "error"),
    [
        (401, False, GameUnauthorized),
        (403, False, GameUnauthorized),
        (403, True, PrivacyRestricted),
        (404, False, GameNotFound),
        (429, False, GameRateLimited),
        (500, False, GameUnavailable),
    ],
)
async def test_errors(status, player, error):
    provider = OpenXblProvider("secret", RequestBudget(), session=Session([Response({}, status)]))
    with pytest.raises(error):
        if player:
            await provider.profile("1")
        else:
            await provider.resolve("name")


@pytest.mark.asyncio
async def test_unknown_shape_and_rate_limit_deferral():
    budget = RequestBudget()
    session = Session([Response({"unexpected": []}), Response({}, 429)])
    provider = OpenXblProvider("secret", budget, session=session)
    with pytest.raises(GameUnavailable):
        await provider.resolve("name")
    with pytest.raises(GameRateLimited):
        await provider.resolve("name")
    with pytest.raises(GameRateLimited):
        await provider.resolve("name")
    assert len(session.calls) == 2


def test_warnings_do_not_expose_values(caplog):
    maps._warned.clear()
    maps.game({"name": {"secret": "hidden"}})
    maps.game({"name": {"secret": "hidden"}})
    assert sum("name" in r.message for r in caplog.records) == 1
    assert "hidden" not in caplog.text


class Clock:
    now_value = datetime(2025, 1, 1, tzinfo=UTC)

    def now(self):
        return self.now_value


class Provider:
    platform = "xbox"
    blocked = False
    score = 9990
    games = [GameProgress("1", "Game", 1, 2, 10, 20, None)]
    unlocks = []

    async def resolve(self, name):
        return PlayerAccount("xbox", "player", name)

    async def profile(self, player_id):
        return PlayerProfile(player_id, "User", self.score)

    async def recent_games(self, player_id):
        if self.blocked:
            raise PrivacyRestricted()
        return self.games

    async def achievements(self, player_id, title_id):
        return self.unlocks


@pytest.mark.asyncio
async def test_pipeline_and_unlink(tmp_path):
    db = Database(tmp_path / "db.sqlite")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()
        collector = AchievementCollector(provider, repo, clock)
        links = AchievementLinks(provider, repo, collector, clock)
        assert not (await links.link(1, 2, "User")).baseline_pending
        player = (await repo.links("xbox"))[0]
        assert await repo.pending("xbox") == []
        provider.blocked = True
        assert await collector.collect(player)
        provider.blocked = False
        provider.score = 10010
        clock.now_value += timedelta(hours=1)
        provider.games = [GameProgress("1", "Game", 2, 2, 20, 20, clock.now())]
        provider.unlocks = [
            UnlockedAchievement("old", "1", "Game", "Old", 1, None, player.linked_at),
            UnlockedAchievement("new", "1", "Game", "New", 10, 0.5, clock.now()),
        ]
        assert not await collector.collect(player)
        events = await repo.pending("xbox")
        assert {e.key for e in events} == {"ach:1:new", "complete:1", "milestone:10000"}
        assert next(e for e in events if e.key == "ach:1:new").rarity_percentage == 0.5
        assert (await repo.state(player))[1] is False
        await links.unlink(1, 2, "xbox")
        async with (
            db.connection() as conn,
            conn.execute("SELECT name,title_name,delivered FROM achievement_events") as cur,
        ):
            assert all(row == (None, None, 1) for row in await cur.fetchall())
        assert not (await links.link(1, 2, "User")).baseline_pending
        assert await repo.pending("xbox") == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_failed_title_retries_and_guilds_are_isolated(tmp_path):
    db = Database(tmp_path / "db.sqlite")
    await db.open()
    await db.migrate()
    try:
        repo, provider, clock = SQLiteAchievements(db), Provider(), Clock()
        collector = AchievementCollector(provider, repo, clock)
        links = AchievementLinks(provider, repo, collector, clock)
        await links.link(1, 2, "User")
        await links.link(3, 2, "User")
        player = next(p for p in await repo.links("xbox") if p.guild_id == 1)
        provider.games = [GameProgress("1", "Game", 2, 2, 20, 20, clock.now())]

        async def fail(*args):
            raise GameUnavailable("offline")

        provider.achievements = fail
        with pytest.raises(GameUnavailable):
            await collector.collect(player)
        assert (await repo.titles(player))["1"].unlocked == 1
        assert (await repo.ranking(3, "xbox"))[0][2] == 9990
        await links.unlink(1, 2, "xbox")
        assert [p.guild_id for p in await repo.links("xbox")] == [3]
    finally:
        await db.close()
