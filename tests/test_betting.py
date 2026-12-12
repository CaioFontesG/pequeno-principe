import asyncio

import pytest

from pequeno_principe.infra.betting import SQLiteBettingRepository
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.betting import BettingService
from pequeno_principe.services.wallet import WalletService


@pytest.fixture
async def betting(tmp_path):
    db = Database(tmp_path / "bet.db")
    await db.open()
    await db.migrate()
    yield BettingService(SQLiteBettingRepository(db)), WalletService(SQLiteWalletRepository(db))
    await db.close()


async def test_concurrent_join_and_settlement(betting):
    service, wallet = betting
    for user in (1, 2):
        await wallet.credit(1, user, 100, "teste")
    bet = await service.create(1, 1, "Quem vence?", "A", "B")
    await asyncio.gather(service.join(1, bet.id, 1, 0, 30), service.join(1, bet.id, 2, 1, 50))
    with pytest.raises(ValueError):
        await service.join(1, bet.id, 1, 1, 1)
    with pytest.raises(ValueError):
        await service.transition(1, bet.id, 2, False, "close")
    with pytest.raises(ValueError):
        await service.repository.get(2, bet.id)
    await service.transition(1, bet.id, 1, False, "close")
    results = await asyncio.gather(
        *(service.transition(1, bet.id, 1, False, "0") for _ in range(2)), return_exceptions=True
    )
    assert sum(isinstance(result, ValueError) for result in results) == 1
    assert await wallet.balance(1, 1) == 150
    assert await wallet.balance(1, 2) == 50
    assert not await service.repository.list_open(1)


@pytest.mark.parametrize("action", ["cancel", "1"])
async def test_refund_without_winners(betting, action):
    service, wallet = betting
    await wallet.credit(1, 1, 10, "teste")
    bet = await service.create(1, 1, "Pergunta", "A", "B")
    await service.join(1, bet.id, 1, 0, 4)
    joined = await service.join(1, bet.id, 1, 0, 6)
    assert joined.stakes[1] == (0, 10)
    if action != "cancel":
        await service.transition(1, bet.id, 2, True, "close")
    await service.transition(1, bet.id, 2, True, action)
    assert await wallet.balance(1, 1) == 10


async def test_insufficient_funds_rolls_back(betting):
    service, wallet = betting
    bet = await service.create(1, 1, "Pergunta", "A", "B")
    with pytest.raises(ValueError):
        await service.join(1, bet.id, 1, 0, 10)
    assert not (await service.repository.get(1, bet.id)).stakes
