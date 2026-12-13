from pequeno_principe.domain.birthdays import Birthday
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.wallet import SQLiteWalletRepository


class SQLiteBirthdays:
    def __init__(self, database: Database):
        self.database = database

    async def set(self, birthday: Birthday) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT INTO birthdays VALUES (?, ?, ?, ?) ON CONFLICT(guild_id, user_id) "
                "DO UPDATE SET day=excluded.day, month=excluded.month",
                (birthday.guild_id, birthday.user_id, birthday.day, birthday.month),
            )

    async def remove(self, guild_id: int, user_id: int) -> bool:
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "DELETE FROM birthdays WHERE guild_id=? AND user_id=?", (guild_id, user_id)
            )
            return cursor.rowcount > 0

    async def list(self, guild_id: int) -> list[Birthday]:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT guild_id, user_id, day, month FROM birthdays WHERE guild_id=?",
                (guild_id,),
            ) as cursor,
        ):
            return [Birthday(*row) for row in await cursor.fetchall()]

    async def awarded(self, guild_id: int, user_id: int, year: int) -> bool:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT 1 FROM birthday_awards WHERE guild_id=? AND user_id=? AND year=?",
                (guild_id, user_id, year),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def award(self, birthday: Birthday, year: int, amount: int) -> bool:
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "INSERT OR IGNORE INTO birthday_awards VALUES (?, ?, ?)",
                (birthday.guild_id, birthday.user_id, year),
            )
            if not cursor.rowcount:
                return False
            await SQLiteWalletRepository.apply_balance_change(
                db, birthday.guild_id, birthday.user_id, amount, "presente de aniversário"
            )
            return True
