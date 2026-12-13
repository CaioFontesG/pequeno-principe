from pequeno_principe.infra.wallet import SQLiteWalletRepository


class SQLiteWordRewards:
    def __init__(self, database):
        self.database = database

    async def reward(self, guild_id, user_id, day, kind):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT day, count FROM word_game_rewards "
                "WHERE guild_id=? AND user_id=? AND kind=?",
                (guild_id, user_id, kind),
            ) as cursor:
                row = await cursor.fetchone()
            if row and row[0] == day and row[1] >= 10:
                return False
            count = row[1] + 1 if row and row[0] == day else 1
            await db.execute(
                "INSERT INTO word_game_rewards VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id,user_id,kind) DO UPDATE SET "
                "day=excluded.day, count=excluded.count",
                (guild_id, user_id, kind, day, count),
            )
            await SQLiteWalletRepository.apply_balance_change(db, guild_id, user_id, 10, kind)
            return True
