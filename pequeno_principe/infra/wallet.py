from pequeno_principe.domain.wallet import InsufficientFunds
from pequeno_principe.infra.database import Database


class SQLiteWalletRepository:
    def __init__(self, database: Database):
        self.database = database

    async def balance(self, guild_id: int, user_id: int) -> int:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT balance FROM wallets WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return row[0] if row else 0

    @staticmethod
    async def apply_balance_change(
        db, guild_id: int, user_id: int, amount: int, reason: str
    ) -> None:
        await db.execute(
            "INSERT OR IGNORE INTO wallets (guild_id, user_id) VALUES (?, ?)",
            (guild_id, user_id),
        )
        cursor = await db.execute(
            "UPDATE wallets SET balance = balance + ? "
            "WHERE guild_id = ? AND user_id = ? AND balance + ? >= 0 "
            "AND balance <= 9223372036854775807 - max(?, 0)",
            (amount, guild_id, user_id, amount, amount),
        )
        if cursor.rowcount != 1:
            if amount < 0:
                raise InsufficientFunds("Saldo insuficiente.")
            raise ValueError("Saldo máximo excedido.")
        await db.execute(
            "INSERT INTO wallet_ledger (guild_id, user_id, amount, reason) VALUES (?, ?, ?, ?)",
            (guild_id, user_id, amount, reason),
        )

    async def credit(self, guild_id: int, user_id: int, amount: int, reason: str) -> None:
        async with self.database.transaction() as db:
            await self.apply_balance_change(db, guild_id, user_id, amount, reason)

    async def debit(self, guild_id: int, user_id: int, amount: int, reason: str) -> None:
        async with self.database.transaction() as db:
            await self.apply_balance_change(db, guild_id, user_id, -amount, reason)

    async def transfer(
        self, guild_id: int, sender: int, recipient: int, amount: int, reason: str
    ) -> None:
        async with self.database.transaction() as db:
            await self.apply_balance_change(db, guild_id, sender, -amount, reason)
            await self.apply_balance_change(db, guild_id, recipient, amount, reason)

    async def reserve(
        self, guild_id: int, escrow_id: str, user_id: int, amount: int, reason: str
    ) -> None:
        async with self.database.transaction() as db:
            await self.reserve_in(db, guild_id, escrow_id, user_id, amount, reason)

    @classmethod
    async def reserve_in(cls, db, guild_id, escrow_id, user_id, amount, reason):
        await cls.apply_balance_change(db, guild_id, user_id, -amount, reason)
        await db.execute(
            "INSERT INTO wallet_escrows VALUES (?, ?, ?, ?) "
            "ON CONFLICT (guild_id, escrow_id, user_id) DO UPDATE SET amount = amount + ? "
            "WHERE amount <= 9223372036854775807 - ?",
            (guild_id, escrow_id, user_id, amount, amount, amount),
        )
        async with db.execute("SELECT changes()") as cursor:
            if (await cursor.fetchone())[0] != 1:
                raise ValueError("Reserva máxima excedida.")

    async def settle(
        self, guild_id: int, escrow_id: str, payouts: dict[int, int], reason: str
    ) -> None:
        async with self.database.transaction() as db:
            await self.settle_in(db, guild_id, escrow_id, payouts, reason)

    @classmethod
    async def settle_in(cls, db, guild_id, escrow_id, payouts, reason):
        async with db.execute(
            "SELECT amount FROM wallet_escrows WHERE guild_id = ? AND escrow_id = ?",
            (guild_id, escrow_id),
        ) as cursor:
            rows = await cursor.fetchall()
        if not rows or sum(row[0] for row in rows) != sum(payouts.values()):
            raise ValueError("A liquidação deve distribuir toda a reserva.")
        for user_id, amount in payouts.items():
            if amount:
                await cls.apply_balance_change(db, guild_id, user_id, amount, reason)
        await db.execute(
            "DELETE FROM wallet_escrows WHERE guild_id = ? AND escrow_id = ?",
            (guild_id, escrow_id),
        )
