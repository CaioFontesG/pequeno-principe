import asyncio
import contextlib
import logging
from dataclasses import replace
from datetime import timedelta

from pequeno_principe.domain.shop import (
    ITEMS,
    validate_color,
    validate_nickname,
    validate_role_name,
)
from pequeno_principe.ports.shop import (
    NicknameUnavailable,
    RoleManager,
    ShopRepository,
    ShopRequest,
    TemporaryNickname,
)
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


logger = logging.getLogger(__name__)
REPOSITORY_RETRY_SECONDS = 60


class RefundFailed(Exception):
    """A purchase was charged and its compensating credit failed."""


class NicknameEffect:
    def __init__(self, repository, manager, clock):
        self.repository, self.manager, self.clock = repository, manager, clock
        self.changed = asyncio.Event()

    async def check(self, request):
        validate_nickname(request.value)
        if request.target_id is None:
            raise ValueError("Escolha uma pessoa para receber o apelido.")
        await self.manager.check(request.guild_id, request.target_id)

    async def apply(self, request):
        previous = await self.manager.check(request.guild_id, request.target_id)
        record = TemporaryNickname(
            request.guild_id,
            request.target_id,
            previous,
            request.value,
            self.clock.now() + timedelta(hours=24),
        )
        await self.repository.add_nickname(record)
        try:
            await self.manager.apply(record.guild_id, record.user_id, record.new_nick)
        except BaseException:
            await asyncio.shield(self.repository.delete_nickname(record.guild_id, record.user_id))
            raise
        self.changed.set()
        return 0, True

    async def run(self):
        while True:
            try:
                await self._run_once()
            except Exception:
                logger.exception("Falha no agendador de apelidos; tentando novamente")
                await asyncio.sleep(REPOSITORY_RETRY_SECONDS)

    async def _run_once(self):
        while True:
            self.changed.clear()
            record = await self.repository.next_nickname()
            if record is None:
                await self.changed.wait()
                continue
            delay = (record.expires_at - self.clock.now()).total_seconds()
            if delay > 0:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self.changed.wait(), timeout=delay)
                continue
            try:
                await self.manager.restore(record)
            except NicknameUnavailable:
                logger.warning(
                    "Não foi possível restaurar apelido em %s para %s",
                    record.guild_id,
                    record.user_id,
                )
            except Exception:
                logger.exception("Falha temporária ao restaurar apelido")
                delay = min(3600, 60 * 2 ** min(record.retries, 6))
                await self.repository.retry_nickname(
                    record, self.clock.now() + timedelta(seconds=delay)
                )
                continue
            await self.repository.delete_nickname(record.guild_id, record.user_id)


class ShopService:
    def __init__(
        self,
        repository: ShopRepository,
        wallet: WalletRepository,
        roles: RoleManager,
        nicknames=None,
        clock=None,
    ):
        self.repository, self.wallet = repository, wallet
        self.effects = {"cor": ColorEffect(roles), "titulo": TitleEffect(roles)}
        if nicknames is not None:
            self.effects["apelido"] = NicknameEffect(repository, nicknames, clock)
        self._locks = [asyncio.Lock() for _ in range(128)]

    async def buy(self, request: ShopRequest) -> bool:
        if request.kind not in ITEMS:
            raise ValueError("Esse item não existe.")
        value = {"cor": validate_color, "titulo": validate_role_name, "apelido": validate_nickname}[
            request.kind
        ](request.value)
        async with self._locks[hash((request.guild_id, request.user_id)) % len(self._locks)]:
            role_id = (
                await self.repository.get_role(request.guild_id, request.user_id, request.kind)
                if request.kind != "apelido"
                else None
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
                if request.kind != "apelido":
                    await self.repository.save_role(
                        request.guild_id, request.user_id, request.kind, role_id
                    )
            except BaseException:
                try:
                    await asyncio.shield(
                        self.wallet.credit(request.guild_id, request.user_id, item.price, "Estorno")
                    )
                except Exception:
                    logger.error(
                        "Falha no estorno da loja: servidor=%s usuário=%s",
                        request.guild_id,
                        request.user_id,
                    )
                    raise RefundFailed from None
                raise
            return positioned
