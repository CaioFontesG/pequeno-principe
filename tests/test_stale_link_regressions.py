from dataclasses import replace
from datetime import timedelta

import pytest
from test_xbox_core_new import Clock
from test_xbox_services_new import Cooldowns, event, player

from pequeno_principe.domain.achievements import AchievementKind
from pequeno_principe.domain.auto_betting import AutoBet
from pequeno_principe.domain.clash import ClashTeam, ClashTournament
from pequeno_principe.domain.game_stats import GameLink
from pequeno_principe.infra.achievements import SQLiteAchievements
from pequeno_principe.infra.auto_betting import SQLiteAutoBetRepository
from pequeno_principe.infra.clash import SQLiteClashRepository
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.services.achievement_cycle import AchievementCycle
from pequeno_principe.services.clash import ClashPoller
from pequeno_principe.services.play_together import PlayTogetherService


@pytest.mark.parametrize("change", ["replace", "delete"])
async def test_auto_market_rejects_stale_link(tmp_path, change):
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        links = SQLiteGameStats(db)
        old = GameLink(1, 2, "lol", "old", "tag", "old")
        await links.save_link(old)
        if change == "replace":
            await links.save_link(replace(old, puuid="new"))
        else:
            await links.delete_link(1, 2, "lol")
        market = AutoBet(0, 1, "lol", 2, "old", "br1", "BR1_1", 300, 600)
        assert await SQLiteAutoBetRepository(db).create(market, 9, "question", {2}) is None
        async with db.connection() as conn, conn.execute("SELECT count(*) FROM bets") as cur:
            assert (await cur.fetchone())[0] == 0
    finally:
        await db.close()


async def test_clash_drops_link_replaced_during_lookup(tmp_path):
    clock = Clock()
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        links = SQLiteGameStats(db)
        old = GameLink(1, 2, "lol", "old", "tag", "old")
        await links.save_link(old)

        class Provider:
            async def clash_tournaments(self, platform):
                return (ClashTournament(7, clock.now() + timedelta(days=1)),)

            async def clash_players(self, puuid, platform):
                await links.save_link(replace(old, puuid="new"))
                return ("team",)

            async def clash_team(self, team_id, platform):
                return ClashTeam(team_id, 7)

        class Publisher:
            calls = []

            async def publish_clash(self, guild, tournament, users):
                self.calls.append(users)
                return True

        publisher = Publisher()
        await ClashPoller(Provider(), links, SQLiteClashRepository(db), publisher, clock).tick()
        assert publisher.calls == [[]]
    finally:
        await db.close()


@pytest.mark.parametrize("platform", ["xbox", "steam"])
@pytest.mark.parametrize("kind", [AchievementKind.ACHIEVEMENT, AchievementKind.MILESTONE])
async def test_cycle_ignores_pending_event_if_link_replaced(tmp_path, platform, kind):
    clock = Clock()
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo = SQLiteAchievements(db)
        old = replace(player(2, clock), platform=platform)
        await repo.save_link(old)
        await repo.insert_event(event(old, "old-event", clock.now() - timedelta(hours=4), kind))
        pending = repo.pending

        async def replace_after_read(platform):
            result = await pending(platform)
            await repo.save_link(replace(old, player_id="new"))
            return result

        repo.pending = replace_after_read

        class Provider:
            async def presences(self, ids):
                return {}

        class Collector:
            async def collect(self, player, cache):
                pass

        class Publisher:
            async def publish_session(self, *args):
                pytest.fail("stale session published")

            async def publish_milestone(self, *args):
                pytest.fail("stale milestone published")

        class Rewards:
            async def award(self, claims):
                pytest.fail("stale event rewarded")

        cycle = AchievementCycle(
            platform,
            Provider(),
            repo,
            Collector(),
            PlayTogetherService(Cooldowns(), clock),
            Publisher(),
            clock,
            rewards=Rewards(),
        )
        await cycle.run()
        assert await pending(platform) == []
    finally:
        await db.close()


@pytest.mark.parametrize("platform", ["xbox", "steam"])
async def test_replacing_link_discards_pending_events(tmp_path, platform):
    clock = Clock()
    db = Database(tmp_path / "db")
    await db.open()
    await db.migrate()
    try:
        repo = SQLiteAchievements(db)
        old = replace(player(2, clock), platform=platform)
        await repo.save_link(old)
        await repo.insert_event(event(old, "old-event", clock.now()))
        await repo.save_link(replace(old, player_id="new"))
        assert await repo.pending(platform) == []
    finally:
        await db.close()
