from pequeno_principe.infra.database import Database


class SQLiteGuideRepository:
    def __init__(self, database: Database):
        self.database = database

    async def channel(self, guild_id: int) -> int | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT guide_channel_id FROM guild_settings WHERE guild_id = ?", (guild_id,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return row[0] if row else None

    async def set_channel(self, guild_id: int, channel_id: int) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT INTO guild_settings (guild_id, guide_channel_id) VALUES (?, ?) "
                "ON CONFLICT(guild_id) DO UPDATE SET guide_channel_id=excluded.guide_channel_id",
                (guild_id, channel_id),
            )
            await db.execute("DELETE FROM guide_messages WHERE guild_id=?", (guild_id,))

    async def messages(self, guild_id: int) -> list[int]:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT message_id FROM guide_messages WHERE guild_id=? ORDER BY position",
                (guild_id,),
            ) as cursor,
        ):
            return [row[0] for row in await cursor.fetchall()]

    async def save(self, guild_id: int, channel_id: int, position: int, message_id: int) -> None:
        async with self.database.connection() as db:
            await db.execute(
                "INSERT OR REPLACE INTO guide_messages VALUES (?, ?, ?, ?)",
                (guild_id, channel_id, position, message_id),
            )

    async def remove_from(self, guild_id: int, position: int) -> None:
        async with self.database.connection() as db:
            await db.execute(
                "DELETE FROM guide_messages WHERE guild_id=? AND position>=?", (guild_id, position)
            )
