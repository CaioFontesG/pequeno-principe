import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from pequeno_principe.domain.shop import validate_color, validate_role_name
from pequeno_principe.domain.wallet import InsufficientFunds
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.shop import SQLiteShopRepository
from pequeno_principe.infra.shop_discord import DiscordRoleManager
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.ports.shop import ShopRequest
from pequeno_principe.services.shop import RefundFailed, ShopService
from pequeno_principe.services.wallet import WalletService


class Roles:
    def __init__(self):
        self.requests = []
        self.fail_check = False
        self.fail_apply = False

    async def check(self, request):
        if self.fail_check:
            raise ValueError("Sem permissão")

    async def apply(self, request):
        self.requests.append(request)
        await asyncio.sleep(0)
        if self.fail_apply:
            raise RuntimeError("Discord indisponível")
        return request.role_id or 42, True


@pytest.fixture
async def shop(tmp_path):
    db = Database(tmp_path / "shop.db")
    await db.open()
    await db.migrate()
    wallet = WalletService(SQLiteWalletRepository(db))
    roles = Roles()
    service = ShopService(SQLiteShopRepository(db), wallet, roles)
    yield service, wallet, roles, db
    await db.close()


def test_validation():
    assert validate_color("aBc123") == "#ABC123"
    for value in ("#fff", "#12345g", "1234567"):
        with pytest.raises(ValueError):
            validate_color(value)
    for value in (" ", "x" * 33, "@cargo", "EVERYONE", "hére"):
        with pytest.raises(ValueError):
            validate_role_name(value)
    assert validate_role_name("  Estrela  ") == "Estrela"


async def test_purchase_reuses_role_and_isolates_guilds(shop):
    service, wallet, roles, _ = shop
    await wallet.credit(1, 2, 1000, "teste")
    request = ShopRequest(1, 2, "cor", "112233")
    await asyncio.gather(service.buy(request), service.buy(request))
    assert [r.role_id for r in roles.requests] == [None, 42]
    assert await wallet.balance(1, 2) == 0
    assert await service.repository.get_role(2, 2, "cor") is None
    with pytest.raises(InsufficientFunds):
        await service.buy(request)
    assert len(roles.requests) == 2


async def test_preconditions_and_refund(shop):
    service, wallet, roles, db = shop
    request = ShopRequest(1, 2, "titulo", "Estrela")
    await wallet.credit(1, 2, 500, "teste")
    roles.fail_check = True
    with pytest.raises(ValueError):
        await service.buy(request)
    roles.fail_check = False
    roles.fail_apply = True
    with pytest.raises(RuntimeError):
        await service.buy(request)
    assert await wallet.balance(1, 2) == 500
    assert await service.repository.get_role(1, 2, "titulo") is None
    async with (
        db.connection() as conn,
        conn.execute("SELECT reason FROM wallet_ledger ORDER BY rowid DESC LIMIT 1") as cursor,
    ):
        assert (await cursor.fetchone())[0] == "Estorno"


async def test_failed_refund_is_reported_without_exposing_error(shop, caplog):
    service, wallet, roles, _ = shop
    await wallet.credit(1, 2, 500, "teste")
    roles.fail_apply = True
    service.wallet.credit = AsyncMock(side_effect=RuntimeError("segredo"))
    with pytest.raises(RefundFailed):
        await service.buy(ShopRequest(1, 2, "titulo", "Estrela"))
    assert await wallet.balance(1, 2) == 0
    assert "segredo" not in caplog.text


async def test_discord_role_permissions_and_duplicate_names():
    top = MagicMock()
    top.position = 10
    top.__le__.return_value = False
    top.__ge__.return_value = False
    member = SimpleNamespace(roles=[], top_role=top)
    me = SimpleNamespace(top_role=top, guild_permissions=SimpleNamespace(manage_roles=True))
    role = MagicMock(id=42, name="novo")
    guild = MagicMock(me=me, owner=object(), roles=[], default_role=object())
    guild.get_member.return_value = member
    guild.get_role.return_value = None
    guild.create_role = AsyncMock(return_value=role)
    guild.edit_role_positions = AsyncMock()
    member.add_roles = AsyncMock()
    bot = MagicMock()
    bot.get_guild.return_value = guild
    manager = DiscordRoleManager(bot)
    request = ShopRequest(1, 2, "titulo", "Estrela")
    await manager.check(request)
    assert await manager.apply(request) == (42, True)
    options = guild.create_role.await_args.kwargs
    assert options["permissions"].value == 0
    assert not options["mentionable"] and not options["hoist"]
    guild.roles = [SimpleNamespace(name="ÉSTRELA")]
    with pytest.raises(ValueError, match="outro cargo"):
        await manager.check(request)
    me.guild_permissions.manage_roles = False
    with pytest.raises(ValueError, match="Gerenciar cargos"):
        await manager.check(request)


async def test_color_role_name_is_safe_unique_and_reused():
    member = SimpleNamespace(display_name="@" + "Lua" * 40, roles=[], top_role=1)
    top = MagicMock(position=2)
    top.__le__.return_value = False
    me = SimpleNamespace(top_role=top, guild_permissions=SimpleNamespace(manage_roles=True))
    member.top_role = MagicMock()
    member.top_role.__ge__.return_value = False
    guild = MagicMock(me=me, owner=object(), roles=[], default_role=0)
    guild.get_member.return_value = member
    guild.get_role.return_value = None
    guild.create_role = AsyncMock(return_value=MagicMock(id=42))
    guild.edit_role_positions = AsyncMock()
    member.add_roles = AsyncMock()
    manager = DiscordRoleManager(SimpleNamespace(get_guild=lambda _: guild))
    request = ShopRequest(1, 2, "cor", "#112233")
    first = manager._name(request, guild, member, None)
    assert first.startswith("🎨 Lua") and len(first) <= 100 and "@" not in first
    guild.roles = [SimpleNamespace(name=first)]
    await manager.check(request)
    await manager.apply(request)
    second = guild.create_role.await_args.kwargs["name"]
    assert second != first and len(second) <= 100 and "@" not in second
    own = SimpleNamespace(name=second)
    guild.roles.append(own)
    assert manager._name(request, guild, member, own) == second
