from pequeno_principe.domain.fun_extra import normalize
from pequeno_principe.infra.wallet import SQLiteWalletRepository


class SQLiteFunExtra:
    def __init__(self, database):
        self.database = database

    async def list_triggers(self, guild_id):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT trigger, response FROM auto_responses WHERE guild_id = ? ORDER BY trigger",
                (guild_id,),
            ) as cursor,
        ):
            return await cursor.fetchall()

    async def add_trigger(self, guild_id, trigger, response):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT count(*) FROM auto_responses WHERE guild_id = ?", (guild_id,)
            ) as cursor:
                if (await cursor.fetchone())[0] >= 50:
                    return False
            cursor = await db.execute(
                "INSERT OR IGNORE INTO auto_responses VALUES (?, ?, ?, ?)",
                (guild_id, trigger, normalize(trigger), response),
            )
            return cursor.rowcount == 1

    async def remove_trigger(self, guild_id, trigger):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "DELETE FROM auto_responses WHERE guild_id = ? AND normalized = ?",
                (guild_id, normalize(trigger)),
            )
            return cursor.rowcount == 1

    async def reward(self, guild_id, user_id, day, now):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT day, count, last_at FROM who_said_rewards "
                "WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ) as cursor:
                row = await cursor.fetchone()
            if row and (now - row[2] < 60 or (row[0] == day and row[1] >= 10)):
                return False
            count = row[1] + 1 if row and row[0] == day else 1
            await db.execute(
                "INSERT INTO who_said_rewards VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id, user_id) DO UPDATE SET day=excluded.day, "
                "count=excluded.count, last_at=excluded.last_at",
                (guild_id, user_id, day, count, now),
            )
            await SQLiteWalletRepository.apply_balance_change(
                db, guild_id, user_id, 10, "quemdisse"
            )
            return True
