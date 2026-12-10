from typing import Protocol


class WalletRepository(Protocol):
    async def balance(self, guild_id: int, user_id: int) -> int: ...

    async def credit(self, guild_id: int, user_id: int, amount: int, reason: str) -> None: ...

    async def debit(self, guild_id: int, user_id: int, amount: int, reason: str) -> None: ...

    async def transfer(
        self, guild_id: int, sender: int, recipient: int, amount: int, reason: str
    ) -> None: ...

    async def reserve(
        self, guild_id: int, escrow_id: str, user_id: int, amount: int, reason: str
    ) -> None: ...

    async def settle(
        self, guild_id: int, escrow_id: str, payouts: dict[int, int], reason: str
    ) -> None: ...
