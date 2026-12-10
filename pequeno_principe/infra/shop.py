import sqlite3
from datetime import datetime

from pequeno_principe.infra.database import Database
from pequeno_principe.ports.shop import TemporaryNickname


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

    async def add_nickname(self, record: TemporaryNickname) -> None:
        try:
            async with self.database.transaction() as db:
                await db.execute(
                    "INSERT INTO temp_nicknames VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        record.guild_id,
                        record.user_id,
                        record.previous_nick,
                        record.new_nick,
                        record.expires_at.isoformat(),
                        record.retries,
                    ),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("Essa pessoa já tem um apelido temporário ativo.") from error

    async def delete_nickname(self, guild_id: int, user_id: int) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "DELETE FROM temp_nicknames WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
            )

    async def next_nickname(self) -> TemporaryNickname | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT guild_id, user_id, previous_nick, new_nick, expires_at, retries "
                "FROM temp_nicknames ORDER BY expires_at LIMIT 1"
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return TemporaryNickname(*row[:4], datetime.fromisoformat(row[4]), row[5]) if row else None

    async def retry_nickname(self, record: TemporaryNickname, when: datetime) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "UPDATE temp_nicknames SET expires_at = ?, retries = retries + 1 "
                "WHERE guild_id = ? AND user_id = ?",
                (when.isoformat(), record.guild_id, record.user_id),
            )
