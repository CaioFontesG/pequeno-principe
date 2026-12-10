from pequeno_principe.ports.wallet import WalletRepository


class WalletService:
    def __init__(self, repository: WalletRepository):
        self.repository = repository

    @staticmethod
    def _validate(amount: int, reason: str) -> None:
        if type(amount) is not int or amount <= 0 or amount > 2**63 - 1:
            raise ValueError("O valor deve ser um inteiro positivo válido.")
        if not reason.strip():
            raise ValueError("Informe o motivo da operação.")

    async def balance(self, guild_id: int, user_id: int) -> int:
        return await self.repository.balance(guild_id, user_id)

    async def credit(self, guild_id: int, user_id: int, amount: int, reason: str) -> None:
        self._validate(amount, reason)
        await self.repository.credit(guild_id, user_id, amount, reason)

    async def debit(self, guild_id: int, user_id: int, amount: int, reason: str) -> None:
        self._validate(amount, reason)
        await self.repository.debit(guild_id, user_id, amount, reason)

    async def transfer(
        self, guild_id: int, sender: int, recipient: int, amount: int, reason: str
    ) -> None:
        self._validate(amount, reason)
        if sender == recipient:
            raise ValueError("Não é possível transferir para si mesmo.")
        await self.repository.transfer(guild_id, sender, recipient, amount, reason)

    async def reserve(
        self, guild_id: int, escrow_id: str, user_id: int, amount: int, reason: str
    ) -> None:
        self._validate(amount, reason)
        if not escrow_id.strip():
            raise ValueError("Reserva inválida.")
        await self.repository.reserve(guild_id, escrow_id, user_id, amount, reason)

    async def settle(
        self, guild_id: int, escrow_id: str, payouts: dict[int, int], reason: str
    ) -> None:
        if not escrow_id.strip() or not reason.strip() or not payouts:
            raise ValueError("Liquidação inválida.")
        for amount in payouts.values():
            self._validate(amount, reason)
        await self.repository.settle(guild_id, escrow_id, payouts, reason)
