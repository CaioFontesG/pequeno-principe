from pequeno_principe.domain.game_stats import GameLink, LiveGame
from pequeno_principe.infra.auto_betting import SQLiteAutoBetRepository
from pequeno_principe.infra.betting import SQLiteBettingRepository
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.ports.game_stats import GameNotFound
from pequeno_principe.services.auto_betting import AutoBetService
from pequeno_principe.services.auto_betting_poller import AutoBetPoller
from pequeno_principe.services.betting import BettingService


class Links:
    def __init__(self):
        self.items = [GameLink(g, 1, "lol", "Pessoa", "x", "p") for g in (1, 2, 3)]

    async def all_links(self, game):
        return self.items

    async def list_links(self, guild_id, game):
        return [item for item in self.items if item.guild_id == guild_id]

    async def get_channel(self, guild_id, game):
        return guild_id if guild_id != 3 else None


class Source:
    def __init__(self):
        self.live_calls = 0
        self.match_calls = 0

    async def live_game(self, puuid, platform):
        self.live_calls += 1
        return LiveGame(42, 420, (), 900)

    async def match(self, match_id, platform):
        self.match_calls += 1
        raise GameNotFound()


class Publisher:
    def __init__(self, betting):
        self.betting = betting
        self.statuses = []
        self.fail = False

    def bot_id(self):
        return 99

    async def publish(self, channel, market):
        if self.fail:
            raise RuntimeError("falha")
        await self.betting.repository.set_message(market.guild_id, market.bet_id, channel, 10)

    async def refresh(self, market):
        bet = await self.betting.repository.get(market.guild_id, market.bet_id)
        self.statuses.append(bet.status)


async def test_discovery_deadlines_and_match_throttle(tmp_path):
    db = Database(tmp_path / "loop.db")
    await db.open()
    await db.migrate()
    now = [1000]
    links, source = Links(), Source()
    for link in links.items:
        await SQLiteGameStats(db).save_link(link)
    betting = BettingService(SQLiteBettingRepository(db, clock=lambda: now[0]))
    repo = SQLiteAutoBetRepository(db)
    service = AutoBetService(repo, betting, links, source, clock=lambda: now[0])
    publisher = Publisher(betting)
    loop = AutoBetPoller(
        "lol", links, source, service, publisher, clock=lambda: now[0], jitter=lambda a, b: 0
    )
    assert await loop.cycle() == 180
    assert source.live_calls == 1
    assert len(await repo.pending()) == 2
    now[0] = 1180
    assert await loop.cycle() == 20
    now[0] = 1200
    await loop.cycle()
    assert source.match_calls == 2
    assert publisher.statuses.count("closed") >= 2
    now[0] = 1360
    await loop.cycle()
    assert source.match_calls == 2
    now[0] = 1500
    await loop.cycle()
    assert source.match_calls == 4
    await db.close()


async def test_publish_failure_cancels_and_no_links_make_no_requests(tmp_path):
    db = Database(tmp_path / "failure.db")
    await db.open()
    await db.migrate()
    links, source = Links(), Source()
    for link in links.items:
        await SQLiteGameStats(db).save_link(link)
    betting = BettingService(SQLiteBettingRepository(db))
    repo = SQLiteAutoBetRepository(db)
    service = AutoBetService(repo, betting, links, source, clock=lambda: 1000)
    publisher = Publisher(betting)
    publisher.fail = True
    loop = AutoBetPoller("lol", links, source, service, publisher, clock=lambda: 1000)
    await loop.cycle()
    assert not await repo.pending()
    assert (await betting.repository.get(1, 1)).status == "cancelled"
    links.items = []
    source.live_calls = 0
    await loop.discover()
    assert source.live_calls == 0
    await db.close()
