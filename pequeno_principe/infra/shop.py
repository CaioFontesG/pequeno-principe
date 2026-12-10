from pequeno_principe.infra.database import Database


class SQLiteShopRepository:
    def __init__(self, database: Database):
        self.database = database

    async def get_role(self, guild_id: int, user_id: int, kind: str) -> int | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT role_id FROM shop_roles WHERE guild_id = ? AND user_id = ? AND kind = ?",
                (guild_id, user_id, kind),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return row[0] if row else None

    async def save_role(self, guild_id: int, user_id: int, kind: str, role_id: int) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT INTO shop_roles VALUES (?, ?, ?, ?) "
                "ON CONFLICT(guild_id, user_id, kind) DO UPDATE SET role_id = excluded.role_id",
                (guild_id, user_id, kind, role_id),
            )
