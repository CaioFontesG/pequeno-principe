class SQLiteMusicPanels:
    def __init__(self, database):
        self.database = database

    async def all(self):
        async with (
            self.database.connection() as db,
            db.execute("SELECT guild_id, channel_id, message_id FROM music_panels") as cur,
        ):
            return await cur.fetchall()

    async def save(self, guild_id, channel_id, message_id):
        async with self.database.connection() as db:
            await db.execute(
                "INSERT OR REPLACE INTO music_panels VALUES (?, ?, ?)",
                (guild_id, channel_id, message_id),
            )

    async def delete(self, guild_id):
        async with self.database.connection() as db:
            await db.execute("DELETE FROM music_panels WHERE guild_id = ?", (guild_id,))
