import asyncio
from dataclasses import replace

from pequeno_principe.domain.shop import ITEMS, validate_color, validate_role_name
from pequeno_principe.ports.shop import RoleManager, ShopRepository, ShopRequest
from pequeno_principe.ports.wallet import WalletRepository


class ColorEffect:
    def __init__(self, roles: RoleManager):
        self.roles = roles

    async def check(self, request: ShopRequest) -> None:
        validate_color(request.value)
        await self.roles.check(request)

    async def apply(self, request: ShopRequest) -> tuple[int, bool]:
        return await self.roles.apply(request)


class TitleEffect(ColorEffect):
    async def check(self, request: ShopRequest) -> None:
        validate_role_name(request.value)
        await self.roles.check(request)


class ShopService:
    def __init__(self, repository: ShopRepository, wallet: WalletRepository, roles: RoleManager):
        self.repository, self.wallet = repository, wallet
        self.effects = {"cor": ColorEffect(roles), "titulo": TitleEffect(roles)}
        self._locks = [asyncio.Lock() for _ in range(128)]

    async def buy(self, request: ShopRequest) -> bool:
        if request.kind not in ITEMS:
            raise ValueError("Esse item não existe.")
        value = (
            validate_color(request.value)
            if request.kind == "cor"
            else validate_role_name(request.value)
        )
        async with self._locks[hash((request.guild_id, request.user_id)) % len(self._locks)]:
            role_id = await self.repository.get_role(
                request.guild_id, request.user_id, request.kind
            )
            request = replace(request, role_id=role_id, value=value)
            effect = self.effects[request.kind]
            await effect.check(request)
            item = ITEMS[request.kind]
            await self.wallet.debit(
                request.guild_id, request.user_id, item.price, f"Loja: {item.name}"
            )
            try:
                role_id, positioned = await effect.apply(request)
                await self.repository.save_role(
                    request.guild_id, request.user_id, request.kind, role_id
                )
            except BaseException:
                await asyncio.shield(
                    self.wallet.credit(request.guild_id, request.user_id, item.price, "Estorno")
                )
                raise
            return positioned
