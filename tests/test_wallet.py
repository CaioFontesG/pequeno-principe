import asyncio

import pytest

from pequeno_principe.domain.wallet import InsufficientFunds
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.wallet import WalletService


@pytest.fixture
async def wallet(tmp_path):
    db = Database(tmp_path / "wallet.db")
    await db.open()
    await db.migrate()
    yield WalletService(SQLiteWalletRepository(db))
    await db.close()


async def test_concurrent_debits_and_guild_isolation(wallet):
    await wallet.credit(1, 2, 100, "teste")
    results = await asyncio.gather(
        *(wallet.debit(1, 2, 10, "teste") for _ in range(20)), return_exceptions=True
    )
    assert sum(isinstance(result, InsufficientFunds) for result in results) == 10
    assert await wallet.balance(1, 2) == 0
    assert await wallet.balance(2, 2) == 0


async def test_escrow_settlement_is_atomic(wallet):
    await wallet.credit(1, 2, 100, "teste")
    await wallet.reserve(1, "bet", 2, 80, "aposta")
    with pytest.raises(ValueError):
        await wallet.settle(1, "bet", {3: 79}, "resultado")
    assert await wallet.balance(1, 3) == 0
    await wallet.settle(1, "bet", {3: 80}, "resultado")
    assert await wallet.balance(1, 2) == 20
    assert await wallet.balance(1, 3) == 80
    with pytest.raises(ValueError):
        await wallet.settle(1, "bet", {3: 80}, "resultado")


@pytest.mark.parametrize("amount", [0, -1, True, 1.5])
async def test_invalid_amounts(wallet, amount):
    with pytest.raises(ValueError):
        await wallet.credit(1, 2, amount, "teste")
