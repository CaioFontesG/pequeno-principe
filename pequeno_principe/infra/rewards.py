from datetime import UTC, datetime

from pequeno_principe.domain.rewards import RewardClaim
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.ports.rewards import LedgerEntry


class SQLiteRewardRepository:
    def __init__(self, database: Database):
        self.database = database

    async def award(self, claim: RewardClaim, day: str, cap: int) -> int:
        if type(claim.amount) is not int or claim.amount <= 0:
            raise ValueError("A recompensa deve ser um inteiro positivo.")
        if type(cap) is not int or cap < 0:
            raise ValueError("O limite deve ser um inteiro não negativo.")
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT granted FROM achievement_rewards WHERE guild_id=? AND user_id=? "
                "AND source=? AND key=?",
                (claim.guild_id, claim.user_id, claim.source, claim.key),
            ) as cursor:
                row = await cursor.fetchone()
            if row is not None:
                return row[0]
            async with db.execute(
                "SELECT COALESCE(SUM(granted), 0) FROM achievement_rewards "
                "WHERE guild_id=? AND user_id=? AND day=?",
                (claim.guild_id, claim.user_id, day),
            ) as cursor:
                total = (await cursor.fetchone())[0]
            granted = min(claim.amount, max(0, cap - total))
            await db.execute(
                "INSERT INTO achievement_rewards "
                "(guild_id,user_id,source,key,amount,granted,reason,day) VALUES (?,?,?,?,?,?,?,?)",
                (
                    claim.guild_id,
                    claim.user_id,
                    claim.source,
                    claim.key,
                    claim.amount,
                    granted,
                    claim.reason,
                    day,
                ),
            )
            if granted:
                await SQLiteWalletRepository.apply_balance_change(
                    db, claim.guild_id, claim.user_id, granted, claim.reason
                )
            return granted

    async def history(self, guild_id: int, user_id: int, limit: int) -> list[LedgerEntry]:
        if type(limit) is not int or limit < 0:
            raise ValueError("O limite deve ser um inteiro não negativo.")
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT amount, reason, created_at FROM wallet_ledger "
                "WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT ?",
                (guild_id, user_id, limit),
            ) as cursor,
        ):
            rows = await cursor.fetchall()
        return [
            LedgerEntry(amount, reason, datetime.fromisoformat(created_at).astimezone(UTC))
            for amount, reason, created_at in rows
        ]
