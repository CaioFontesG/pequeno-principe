import pytest

from pequeno_principe.domain.game_stats import (
    GameLink,
    LiveGame,
    LolParticipant,
    Match,
    Participant,
)
from pequeno_principe.domain.rewards import RewardClaim
from pequeno_principe.infra.auto_betting import SQLiteAutoBetRepository
from pequeno_principe.infra.betting import SQLiteBettingRepository
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.infra.lol_mappers import map_live_game
from pequeno_principe.infra.rewards import SQLiteRewardRepository
from pequeno_principe.infra.riot import TftRiotSource
from pequeno_principe.infra.riot_lol import RiotApiLolProvider
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameRateLimited,
    GameSourceError,
    GameUnauthorized,
    GameUnavailable,
)
from pequeno_principe.services.auto_betting import AutoBetService
from pequeno_principe.services.betting import BettingService
from pequeno_principe.services.wallet import WalletService


class Links:
    async def list_links(self, guild_id, game):
        return [GameLink(guild_id, 2, game, "Outro", "x", "other")]


class Matches:
    result = None

    async def match(self, match_id, platform):
        if self.result is None:
            raise GameNotFound()
        return self.result


@pytest.mark.parametrize(
    "error", [GameSourceError, GameRateLimited, GameUnauthorized, GameUnavailable]
)
async def test_source_failure_refunds_at_deadline(tmp_path, error):
    db = Database(tmp_path / "failure.db")
    await db.open()
    await db.migrate()
    for game in ("lol", "tft"):
        await SQLiteGameStats(db).save_link(GameLink(1, 1, game, "A", "x", "target"))
    now = [1000]
    betting = BettingService(SQLiteBettingRepository(db, clock=lambda: now[0]))
    wallet = WalletService(SQLiteWalletRepository(db))
    repo = SQLiteAutoBetRepository(db)

    class FailingMatches:
        async def match(self, match_id, platform):
            raise error()

    service = AutoBetService(repo, betting, Links(), FailingMatches(), clock=lambda: now[0])
    market = await service.open(
        GameLink(1, 1, "lol", "A", "x", "target"), LiveGame(1, 420, (), 999), 99
    )
    for user in (3, 4):
        await wallet.credit(1, user, 100, "teste")
        await betting.join(1, market.bet_id, user, user - 3, 30)
    now[0] = market.give_up_at - 1
    with pytest.raises(error):
        await service.process(market)
    assert (await betting.repository.get(1, market.bet_id)).status == "closed"
    assert await wallet.balance(1, 3) == 70
    assert await repo.pending()
    now[0] = market.give_up_at
    await service.process(market)
    await service.process(market)
    assert (await betting.repository.get(1, market.bet_id)).status == "cancelled"
    assert [await wallet.balance(1, user) for user in (3, 4)] == [100, 100]
    assert not await repo.pending()
    await db.close()


def player(puuid, duration=0, win=False):
    return LolParticipant(puuid, "", win, 0, 0, 0, 0, 0, 0, duration, 0, 0, 0)


async def test_market_restart_deadline_and_refund(tmp_path):
    db = Database(tmp_path / "auto.db")
    await db.open()
    await db.migrate()
    for game in ("lol", "tft"):
        await SQLiteGameStats(db).save_link(GameLink(1, 1, game, "A", "x", "target"))
    now = [1000]
    betting = BettingService(SQLiteBettingRepository(db, clock=lambda: now[0]))
    wallet = WalletService(SQLiteWalletRepository(db))
    repo = SQLiteAutoBetRepository(db)
    matches = Matches()
    service = AutoBetService(repo, betting, Links(), matches, clock=lambda: now[0])
    link = GameLink(1, 1, "lol", "Fulano", "x", "target")
    live = LiveGame(42, 420, (player("target"), player("other")), 900)
    market = await service.open(link, live, 99)
    assert market.match_id == "BR1_42"
    assert await service.open(link, live, 99) is None
    await wallet.credit(1, 3, 100, "teste")
    with pytest.raises(ValueError, match="nessa partida"):
        await betting.join(1, market.bet_id, 2, 0, 1)
    await betting.join(1, market.bet_id, 3, 0, 30)
    now[0] = 1200
    with pytest.raises(ValueError, match="prazo"):
        await betting.join(1, market.bet_id, 3, 0, 1)
    await service.process_pending()
    assert (await betting.repository.get(1, market.bet_id)).status == "closed"
    assert await repo.pending()
    now[0] = market.give_up_at
    await service.process_pending()
    await service.process(market)
    assert await wallet.balance(1, 3) == 100
    assert not await repo.pending()
    await db.close()


async def test_result_and_remake(tmp_path):
    db = Database(tmp_path / "result.db")
    await db.open()
    await db.migrate()
    for game in ("lol", "tft"):
        await SQLiteGameStats(db).save_link(GameLink(1, 1, game, "A", "x", "target"))
    now = [1000]
    betting = BettingService(SQLiteBettingRepository(db, clock=lambda: now[0]))
    matches = Matches()
    service = AutoBetService(
        SQLiteAutoBetRepository(db), betting, Links(), matches, clock=lambda: now[0]
    )
    link = GameLink(1, 1, "lol", "Fulano", "x", "target")
    for game_id, duration, expected in ((1, 301, "resolved_0"), (2, 300, "cancelled")):
        market = await service.open(link, LiveGame(game_id, 420, (), 999), 99)
        now[0] = 1300
        matches.result = Match(market.match_id, (player("target", duration, True),))
        await service.process(market)
        assert (await betting.repository.get(1, market.bet_id)).status == expected
        now[0] = 1000
    await db.close()


async def test_live_filters_and_start_time():
    data = {"gameId": 7, "gameQueueConfigId": 1100, "gameStartTime": 1234000}
    tft = TftRiotSource("key")
    lol = RiotApiLolProvider("key")

    async def request(host, path):
        assert "spectator" in path
        return data

    tft._request = request
    lol._request = request
    assert (await tft.live_game("p")).started_at == 1234
    assert await lol.live_game("p") is None
    data["gameQueueConfigId"] = 420
    assert await tft.live_game("p") is None
    assert (await lol.live_game("p")).id == 7
    assert map_live_game({}).started_at == 0

    async def missing(host, path):
        raise GameNotFound()

    tft._request = missing
    assert await tft.live_game("p") is None


@pytest.mark.parametrize("status", [200, 404])
async def test_tft_spectator_http(status):
    calls = []

    class Response:
        headers = {}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def json(self, **kwargs):
            return {"gameId": 7, "gameQueueConfigId": 1100, "gameStartTime": 1234000}

    class Session:
        def get(self, url, **kwargs):
            calls.append((url, kwargs))
            response = Response()
            response.status = status
            return response

    game = await TftRiotSource("key", session=Session()).live_game("p/1")
    assert (game.id if game else None) == (7 if status == 200 else None)
    assert (
        calls[0][0]
        == "https://br1.api.riotgames.com/lol/spectator/tft/v5/active-games/by-puuid/p%2F1"
    )
    assert calls[0][1]["headers"] == {"X-Riot-Token": "key"}


async def test_automatic_payout_does_not_consume_achievement_cap(tmp_path):
    db = Database(tmp_path / "payout.db")
    await db.open()
    await db.migrate()
    for game in ("lol", "tft"):
        await SQLiteGameStats(db).save_link(GameLink(1, 1, game, "A", "x", "target"))
    now = [1000]
    wallet = WalletService(SQLiteWalletRepository(db))
    betting = BettingService(SQLiteBettingRepository(db, clock=lambda: now[0]))
    matches = Matches()
    service = AutoBetService(
        SQLiteAutoBetRepository(db), betting, Links(), matches, clock=lambda: now[0]
    )
    market = await service.open(
        GameLink(1, 1, "lol", "A", "x", "target"), LiveGame(1, 420, (), 999), 99
    )
    await wallet.credit(1, 3, 100, "teste")
    await wallet.credit(1, 4, 100, "teste")
    await betting.join(1, market.bet_id, 3, 0, 100)
    await betting.join(1, market.bet_id, 4, 1, 100)
    now[0] = 1300
    matches.result = Match(market.match_id, (player("target", 301, True),))
    await service.process(market)
    assert await wallet.balance(1, 3) == 200
    rewards = SQLiteRewardRepository(db)
    assert (
        await rewards.award(RewardClaim(1, 3, "xbox", "a", 300, "conquista"), "2026-01-01", 300)
        == 300
    )
    assert await wallet.balance(1, 3) == 500
    await db.close()


@pytest.mark.parametrize(("placement", "status"), [(4, "resolved_0"), (5, "resolved_1")])
async def test_tft_placement(tmp_path, placement, status):
    db = Database(tmp_path / "tft.db")
    await db.open()
    await db.migrate()
    for game in ("lol", "tft"):
        await SQLiteGameStats(db).save_link(GameLink(1, 1, game, "A", "x", "target"))
    now = [1000]
    betting = BettingService(SQLiteBettingRepository(db, clock=lambda: now[0]))
    matches = Matches()
    service = AutoBetService(
        SQLiteAutoBetRepository(db), betting, Links(), matches, clock=lambda: now[0]
    )
    link = GameLink(1, 1, "tft", "Fulano", "x", "target")
    market = await service.open(link, LiveGame(1, 1100, (), 999), 99)
    matches.result = Match(market.match_id, (Participant("target", placement, 8),))
    now[0] = 1300
    await service.process(market)
    assert (await betting.repository.get(1, market.bet_id)).status == status
    await db.close()
