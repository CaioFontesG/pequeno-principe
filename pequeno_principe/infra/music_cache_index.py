from pequeno_principe.infra.database import Database


class SQLiteMusicCacheIndex:
    def __init__(self, database: Database):
        self.database = database

    async def all(self):
        async with (
            self.database.connection() as db,
            db.execute("SELECT key, filename, size, last_used FROM music_cache") as cursor,
        ):
            return await cursor.fetchall()

    async def put(self, key, filename, size, last_used):
        async with self.database.connection() as db:
            await db.execute(
                "INSERT OR REPLACE INTO music_cache VALUES (?, ?, ?, ?)",
                (key, filename, size, last_used),
            )

    async def remove(self, key):
        async with self.database.connection() as db:
            await db.execute("DELETE FROM music_cache WHERE key = ?", (key,))
