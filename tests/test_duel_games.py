import asyncio

import pytest

from pequeno_principe.domain.duel_games import Board
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.duel_games import SQLiteGameEscrows
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.duel_games import DuelGames


def test_board_rules():
    board = Board()
    with pytest.raises(ValueError):
        board.play(0, 2)
    for position, player in [(0, 1), (3, 2), (1, 1), (4, 2), (2, 1)]:
        board = board.play(position, player)
    assert board.result() == 1
    with pytest.raises(ValueError):
        board.play(5, 2)
    assert Board((1, 2, 1, 1, 2, 2, 2, 1, 1)).result() == 0


async def test_escrow_atomic_recovery_and_concurrency(tmp_path):
    db = Database(tmp_path / "games.db")
    await db.open()
    try:
        await db.migrate()
        wallet, games = SQLiteWalletRepository(db), SQLiteGameEscrows(db)
        await wallet.credit(1, 1, 100, "teste")
        with pytest.raises(ValueError):
            await games.reserve(1, 1, 2, 20)
        assert await wallet.balance(1, 1) == 100
        await wallet.credit(1, 2, 100, "teste")
        game = await games.reserve(1, 1, 2, 20)
        assert not await games.settle(2, game, 1)
        results = await asyncio.gather(games.settle(1, game, 1), games.settle(1, game, 2))
        assert sorted(results) == [False, True]
        assert await wallet.balance(1, 1) + await wallet.balance(1, 2) == 200
        await games.reserve(1, 1, 2, 10)
        balances = [await wallet.balance(1, user) for user in (1, 2)]
        await games.recover()
        await games.recover()
        assert [await wallet.balance(1, user) for user in (1, 2)] == [v + 10 for v in balances]
    finally:
        await db.close()


def test_service_validation_and_random():
    class Random:
        def choice(self, values):
            return values[1]

    service = DuelGames(None, Random())
    assert service.winner(1, 2) == 2
    for args in [(1, 1, False, 1), (1, 2, True, 1), (1, 2, False, -1)]:
        with pytest.raises(ValueError):
            service.validate(*args)
    with pytest.raises(ValueError):
        service.validate(1, 2, False, 0, duel=True)
