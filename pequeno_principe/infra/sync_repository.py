from pequeno_principe.infra.database import Database


class SyncRepository:
    def __init__(self, database: Database):
        self.database = database

    async def get(self, guild_id: int) -> str | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT command_hash FROM guild_command_sync WHERE guild_id = ?", (guild_id,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return row[0] if row else None

    async def set(self, guild_id: int, value: str) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT INTO guild_command_sync VALUES (?, ?) ON CONFLICT(guild_id) "
                "DO UPDATE SET command_hash = excluded.command_hash",
                (guild_id, value),
            )

    async def delete(self, guild_id: int) -> None:
        async with self.database.transaction() as db:
            await db.execute("DELETE FROM guild_command_sync WHERE guild_id = ?", (guild_id,))
