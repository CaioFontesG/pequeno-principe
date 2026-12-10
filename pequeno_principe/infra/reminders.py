from datetime import datetime

from pequeno_principe.domain.reminders import Reminder


def reminder(row):
    return Reminder(*row[:5], datetime.fromisoformat(row[5]))


class SQLiteReminders:
    def __init__(self, database):
        self.database = database

    async def create(self, guild_id, channel_id, user_id, text, due_at, limit):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT COUNT(*) FROM reminders WHERE guild_id=? AND user_id=?", (guild_id, user_id)
            ) as cursor:
                if (await cursor.fetchone())[0] >= limit:
                    raise ValueError(
                        "Você já tem 20 lembretes neste servidor. Cancele algum primeiro."
                    )
            cursor = await db.execute(
                "INSERT INTO reminders(guild_id,channel_id,user_id,text,due_at) VALUES (?,?,?,?,?)",
                (guild_id, channel_id, user_id, text, due_at.isoformat()),
            )
            return Reminder(cursor.lastrowid, guild_id, channel_id, user_id, text, due_at)

    async def list(self, guild_id, user_id):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT * FROM reminders WHERE guild_id=? AND user_id=? ORDER BY due_at LIMIT 20",
                (guild_id, user_id),
            ) as cursor,
        ):
            return [reminder(row) for row in await cursor.fetchall()]

    async def cancel(self, guild_id, user_id, reminder_id):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "DELETE FROM reminders WHERE guild_id=? AND user_id=? AND id=?",
                (guild_id, user_id, reminder_id),
            )
            return bool(cursor.rowcount)

    async def next_due(self):
        async with (
            self.database.connection() as db,
            db.execute("SELECT MIN(due_at) FROM reminders") as cursor,
        ):
            row = await cursor.fetchone()
            return datetime.fromisoformat(row[0]) if row[0] else None

    async def due(self, now):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT * FROM reminders WHERE due_at<=? ORDER BY due_at LIMIT 100",
                (now.isoformat(),),
            ) as cursor,
        ):
            return [reminder(row) for row in await cursor.fetchall()]
