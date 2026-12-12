from datetime import UTC, datetime, timedelta

from pequeno_principe.infra.database import Database


class SQLiteInviteCooldowns:
    def __init__(self, database: Database):
        self._database = database

    async def try_claim(
        self, guild_id: int, title_key: str, now: datetime, cooldown: timedelta
    ) -> bool:
        now = now.astimezone(UTC)
        async with self._database.transaction() as db:
            async with db.execute(
                "SELECT claimed_at FROM play_together_cooldowns "
                "WHERE guild_id = ? AND title_key = ?",
                (guild_id, title_key),
            ) as cursor:
                row = await cursor.fetchone()
            if row is not None and now - datetime.fromisoformat(row[0]) < cooldown:
                return False
            await db.execute(
                "INSERT INTO play_together_cooldowns VALUES (?, ?, ?) "
                "ON CONFLICT(guild_id, title_key) DO UPDATE SET claimed_at = excluded.claimed_at",
                (guild_id, title_key, now.isoformat()),
            )
            return True
