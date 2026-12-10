import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.domain.shop import validate_nickname
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.shop import SQLiteShopRepository
from pequeno_principe.infra.shop_discord import DiscordNicknameManager
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.ports.shop import NicknameUnavailable, ShopRequest, TemporaryNickname
from pequeno_principe.services.shop import NicknameEffect, ShopService
from pequeno_principe.services.wallet import WalletService


@pytest.fixture
async def context(tmp_path):
    db = Database(tmp_path / "nick.db")
    await db.open()
    await db.migrate()
    repository = SQLiteShopRepository(db)
    wallet = WalletService(SQLiteWalletRepository(db))
    clock = SimpleNamespace(now=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    manager = SimpleNamespace(
        check=AsyncMock(return_value=None), apply=AsyncMock(), restore=AsyncMock()
    )
    service = ShopService(repository, wallet, None, manager, clock)
    yield service, repository, wallet, manager, clock
    await db.close()


async def test_purchase_and_duplicate_and_refund(context):
    service, repository, wallet, manager, clock = context
    await wallet.credit(1, 2, 1500, "teste")
    request = ShopRequest(1, 2, "apelido", "Estrela", target_id=3)
    await service.buy(request)
    record = await repository.next_nickname()
    assert record == TemporaryNickname(1, 3, None, "Estrela", clock.now() + timedelta(hours=24))
    with pytest.raises(ValueError, match="ativo"):
        await service.buy(request)
    assert await wallet.balance(1, 2) == 1000
    manager.apply.side_effect = RuntimeError("falha")
    with pytest.raises(RuntimeError):
        await service.buy(ShopRequest(1, 2, "apelido", "Lua", target_id=4))
    assert await wallet.balance(1, 2) == 1000
    assert (await repository.next_nickname()).user_id == 3


async def test_scheduler_expired_retry_and_wakeup(context):
    _, repository, _, manager, clock = context
    effect = NicknameEffect(repository, manager, clock)
    record = TemporaryNickname(1, 3, "Antes", "Novo", clock.now() - timedelta(seconds=1))
    await repository.add_nickname(record)
    manager.restore.side_effect = [RuntimeError("temporário"), None]
    task = asyncio.create_task(effect.run())
    try:
        for _ in range(100):
            await asyncio.sleep(0.01)
            current = await repository.next_nickname()
            if current and current.retries:
                break
        assert current.retries == 1
        assert current.expires_at == clock.now() + timedelta(seconds=60)
        await repository.add_nickname(TemporaryNickname(2, 3, None, "Lua", clock.now()))
        effect.changed.set()
        for _ in range(100):
            await asyncio.sleep(0.01)
            if manager.restore.await_count == 2:
                break
        assert manager.restore.await_count == 2
        assert (await repository.next_nickname()).guild_id == 1
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_scheduler_removes_permanent_failure(context):
    _, repository, _, manager, clock = context
    await repository.add_nickname(TemporaryNickname(1, 3, None, "Lua", clock.now()))
    manager.restore.side_effect = NicknameUnavailable()
    task = asyncio.create_task(NicknameEffect(repository, manager, clock).run())
    try:
        for _ in range(100):
            await asyncio.sleep(0.01)
            if await repository.next_nickname() is None:
                break
        assert await repository.next_nickname() is None
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.parametrize("operation", ["next_nickname", "retry_nickname", "delete_nickname"])
async def test_scheduler_recovers_from_repository_failure(context, monkeypatch, caplog, operation):
    _, repository, _, manager, clock = context
    await repository.add_nickname(TemporaryNickname(1, 3, None, "Lua", clock.now()))
    original = getattr(repository, operation)
    calls = 0

    async def flaky(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("banco ocupado")
        return await original(*args)

    monkeypatch.setattr(repository, operation, flaky)
    monkeypatch.setattr("pequeno_principe.services.shop.REPOSITORY_RETRY_SECONDS", 0.01)
    if operation == "retry_nickname":
        manager.restore.side_effect = [RuntimeError("temporário"), RuntimeError("temporário")]
    effect = NicknameEffect(repository, manager, clock)
    task = asyncio.create_task(effect.run())
    try:
        for _ in range(200):
            await asyncio.sleep(0.01)
            if calls >= 2:
                break
        assert calls >= 2
        assert "Falha no agendador de apelidos" in caplog.text
        assert not task.done()
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


def test_nickname_validation():
    assert validate_nickname(" Lua ") == "Lua"
    for value in (" ", "x" * 33, "<@123>", "@everyone"):
        with pytest.raises(ValueError):
            validate_nickname(value)


async def test_discord_restore_preserves_manual_change():
    role = 2
    member = SimpleNamespace(id=3, bot=False, top_role=role, nick="Mudou", edit=AsyncMock())
    guild = SimpleNamespace(
        owner_id=1,
        me=SimpleNamespace(top_role=3, guild_permissions=SimpleNamespace(manage_nicknames=True)),
        fetch_member=AsyncMock(return_value=member),
    )
    manager = DiscordNicknameManager(SimpleNamespace(get_guild=lambda _: guild))
    record = TemporaryNickname(1, 3, "Antes", "Novo", datetime.now(UTC))
    await manager.restore(record)
    member.edit.assert_not_awaited()
    member.nick = "Novo"
    await manager.restore(record)
    assert member.edit.await_args.kwargs["nick"] == "Antes"
    guild.me.guild_permissions.manage_nicknames = False
    with pytest.raises(NicknameUnavailable):
        await manager.restore(record)
