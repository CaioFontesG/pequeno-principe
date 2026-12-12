import json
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
                "SELECT MIN(CASE WHEN e.reminder_sent=0 AND COALESCE(s.abandoned,0)=0 "
                "THEN MIN(datetime(e.starts_at), COALESCE(datetime(s.retry_at), "
                "datetime(e.starts_at, '-15 minutes'))) ELSE datetime(e.starts_at) END) "
                "FROM events e LEFT JOIN event_reminder_state s ON s.event_id=e.id "
                "WHERE e.closed=0"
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
                "SELECT e.* FROM events e LEFT JOIN event_reminder_state s ON s.event_id=e.id "
                "WHERE e.closed=0 AND (datetime(e.starts_at)<=datetime(?) "
                "OR (e.reminder_sent=0 AND COALESCE(s.abandoned,0)=0 "
                "AND COALESCE(datetime(s.retry_at), datetime(e.starts_at, '-15 minutes')) "
                "<=datetime(?))) ORDER BY e.starts_at LIMIT 100",
                (now.isoformat(), now.isoformat()),
            ) as cursor,
        ):
            return [event(row) for row in await cursor.fetchall()]

    async def reminder_batches(self, guild_id, event_id):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT 1 FROM event_reminder_state WHERE event_id=?", (event_id,)
            ) as cursor:
                initialized = await cursor.fetchone()
            if not initialized:
                async with db.execute(
                    "SELECT r.user_id FROM event_responses r JOIN events e ON e.id=r.event_id "
                    "WHERE e.guild_id=? AND e.id=? AND e.closed=0 AND r.response='vou' "
                    "ORDER BY r.user_id",
                    (guild_id, event_id),
                ) as cursor:
                    users = [row[0] for row in await cursor.fetchall()]
                await db.execute(
                    "INSERT INTO event_reminder_state(event_id) "
                    "SELECT id FROM events WHERE guild_id=? AND id=? AND closed=0",
                    (guild_id, event_id),
                )
                for start in range(0, len(users), 50):
                    await db.execute(
                        "INSERT INTO event_reminder_batches(event_id,batch_number,users) "
                        "VALUES (?,?,?)",
                        (event_id, start // 50, json.dumps(users[start : start + 50])),
                    )
            async with db.execute(
                "SELECT b.batch_number,b.users FROM event_reminder_batches b "
                "JOIN events e ON e.id=b.event_id WHERE e.guild_id=? AND e.id=? "
                "AND e.closed=0 AND b.delivered=0 ORDER BY b.batch_number",
                (guild_id, event_id),
            ) as cursor:
                return [(number, json.loads(users)) for number, users in await cursor.fetchall()]

    async def mark_batch_delivered(self, guild_id, event_id, number):
        async with self.database.transaction() as db:
            await db.execute(
                "UPDATE event_reminder_batches SET delivered=1 WHERE event_id=? AND batch_number=? "
                "AND EXISTS (SELECT 1 FROM events WHERE id=? AND guild_id=?)",
                (event_id, number, event_id, guild_id),
            )

    async def defer_reminder(self, guild_id, event_id, retry_at, abandoned=False):
        async with self.database.transaction() as db:
            await db.execute(
                "UPDATE event_reminder_state SET retry_at=?,abandoned=? WHERE event_id=? "
                "AND EXISTS (SELECT 1 FROM events WHERE id=? AND guild_id=?)",
                (retry_at.isoformat(), abandoned, event_id, event_id, guild_id),
            )

    async def mark_reminded(self, guild_id, event_id):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "UPDATE events SET reminder_sent=1 WHERE guild_id=? AND id=? "
                "AND closed=0 AND reminder_sent=0 AND NOT EXISTS "
                "(SELECT 1 FROM event_reminder_batches WHERE event_id=? AND delivered=0)",
                (guild_id, event_id, event_id),
            )
            return bool(cursor.rowcount)

    async def close(self, guild_id, event_id):
        async with self.database.transaction() as db:
            await db.execute(
                "UPDATE events SET closed=1 WHERE guild_id=? AND id=?", (guild_id, event_id)
            )
