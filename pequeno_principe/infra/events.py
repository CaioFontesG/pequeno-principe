from datetime import datetime

from pequeno_principe.domain.events import Event


def event(row):
    return Event(*row[:6], datetime.fromisoformat(row[6]), row[7], bool(row[8]), bool(row[9]))


class SQLiteEvents:
    def __init__(self, database):
        self.database = database

    async def create(self, guild_id, channel_id, creator_id, name, description, starts_at):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "INSERT INTO events(guild_id,channel_id,creator_id,name,description,starts_at) "
                "VALUES (?,?,?,?,?,?)",
                (guild_id, channel_id, creator_id, name, description, starts_at.isoformat()),
            )
            event_id = cursor.lastrowid
        return await self.get(guild_id, event_id)

    async def get(self, guild_id, event_id):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT * FROM events WHERE guild_id=? AND id=?", (guild_id, event_id)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return event(row) if row else None

    async def list(self, guild_id):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT * FROM events WHERE guild_id=? AND closed=0 ORDER BY starts_at LIMIT 100",
                (guild_id,),
            ) as cursor,
        ):
            return [event(row) for row in await cursor.fetchall()]

    async def set_message(self, guild_id, event_id, message_id):
        async with self.database.transaction() as db:
            await db.execute(
                "UPDATE events SET message_id=? WHERE guild_id=? AND id=?",
                (message_id, guild_id, event_id),
            )

    async def cancel(self, guild_id, event_id, user_id, manager):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "UPDATE events SET closed=1 WHERE guild_id=? AND id=? AND closed=0 "
                "AND (creator_id=? OR ?)",
                (guild_id, event_id, user_id, manager),
            )
            return bool(cursor.rowcount)

    async def respond(self, guild_id, event_id, user_id, response, now):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT 1 FROM events WHERE guild_id=? AND id=? AND closed=0 AND starts_at>?",
                (guild_id, event_id, now.isoformat()),
            ) as cursor:
                if not await cursor.fetchone():
                    return False
            await db.execute(
                "INSERT INTO event_responses VALUES (?,?,?) ON CONFLICT(event_id,user_id) "
                "DO UPDATE SET response=excluded.response",
                (event_id, user_id, response),
            )
            return True

    async def responses(self, guild_id, event_id):
        result = {"vou": [], "talvez": [], "nao": []}
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT r.user_id,r.response FROM event_responses r "
                "JOIN events e ON e.id=r.event_id WHERE e.guild_id=? AND e.id=? ORDER BY r.user_id",
                (guild_id, event_id),
            ) as cursor,
        ):
            async for user_id, response in cursor:
                result[response].append(user_id)
        return result

    async def next_due(self):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT MIN(CASE WHEN reminder_sent=0 THEN datetime(starts_at, '-15 minutes') "
                "ELSE datetime(starts_at) END) FROM events WHERE closed=0"
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if not row[0]:
            return None
        from datetime import UTC

        return (
            datetime.fromisoformat(row[0]).replace(tzinfo=UTC)
            if "+" not in row[0]
            else datetime.fromisoformat(row[0])
        )

    async def due(self, now):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT * FROM events WHERE closed=0 AND (datetime(starts_at)<=datetime(?) "
                "OR (reminder_sent=0 AND datetime(starts_at, '-15 minutes')<=datetime(?))) "
                "ORDER BY starts_at LIMIT 100",
                (now.isoformat(), now.isoformat()),
            ) as cursor,
        ):
            return [event(row) for row in await cursor.fetchall()]

    async def mark_reminded(self, guild_id, event_id):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "UPDATE events SET reminder_sent=1 WHERE guild_id=? AND id=? "
                "AND closed=0 AND reminder_sent=0",
                (guild_id, event_id),
            )
            return bool(cursor.rowcount)

    async def close(self, guild_id, event_id):
        async with self.database.transaction() as db:
            await db.execute(
                "UPDATE events SET closed=1 WHERE guild_id=? AND id=?", (guild_id, event_id)
            )
