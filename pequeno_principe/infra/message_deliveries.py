from datetime import UTC, datetime, timedelta

from pequeno_principe.ports.messages import LedgerEntry


class SQLiteDeliveryLedger:
    def __init__(self, database):
        self.database = database

    async def get(self, guild_id, channel_key, batch_key):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT nonce, message_id, created_at FROM message_deliveries "
                "WHERE guild_id = ? AND channel_key = ? AND batch_key = ?",
                (guild_id, channel_key, batch_key),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return (
            LedgerEntry(row[0], row[1], datetime.fromisoformat(row[2]).astimezone(UTC))
            if row
            else None
        )

    async def begin(self, guild_id, channel_key, batch_key, nonce):
        now = datetime.now(UTC)
        async with self.database.transaction() as db:
            await db.execute(
                "DELETE FROM message_deliveries WHERE created_at < ?",
                ((now - timedelta(days=7)).isoformat(),),
            )
            await db.execute(
                "INSERT OR IGNORE INTO message_deliveries "
                "(guild_id, channel_key, batch_key, nonce, state, created_at) "
                "VALUES (?, ?, ?, ?, 'sending', ?)",
                (guild_id, channel_key, batch_key, nonce, now.isoformat()),
            )

    async def confirm(self, guild_id, channel_key, batch_key, message_id):
        async with self.database.connection() as db:
            await db.execute(
                "UPDATE message_deliveries SET state = 'sent', message_id = ? "
                "WHERE guild_id = ? AND channel_key = ? AND batch_key = ?",
                (message_id, guild_id, channel_key, batch_key),
            )
