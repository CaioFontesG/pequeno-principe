from pequeno_principe.infra.database import Database


class SQLiteClashRepository:
    def __init__(self, database: Database):
        self.database = database

    async def delivered(self, guild: int, tournament: int) -> bool:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT 1 FROM clash_deliveries WHERE guild_id=? AND tournament_id=?",
                (guild, tournament),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def mark_delivered(self, guild: int, tournament: int) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT OR IGNORE INTO clash_deliveries VALUES (?, ?)", (guild, tournament)
            )
