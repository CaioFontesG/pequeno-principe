from dataclasses import replace

from pequeno_principe.domain.fun import Quote


class SQLiteQuotes:
    def __init__(self, database):
        self.database = database

    async def add(self, quote):
        async with self.database.connection() as db:
            cursor = await db.execute(
                "INSERT OR IGNORE INTO quotes(guild_id, channel_id, message_id, author_id, "
                "author_name, content) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    quote.guild_id,
                    quote.channel_id,
                    quote.message_id,
                    quote.author_id,
                    quote.author_name,
                    quote.content,
                ),
            )
            return replace(quote, id=cursor.lastrowid) if cursor.rowcount else None

    async def get(self, guild_id, quote_id):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT * FROM quotes WHERE guild_id=? AND id=?", (guild_id, quote_id)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return Quote(*row) if row else None

    async def random(self, guild_id, author_id, rng, visible=lambda _: True):
        query = "SELECT * FROM quotes WHERE guild_id=?"
        params = [guild_id]
        if author_id is not None:
            query += " AND author_id=?"
            params.append(author_id)
        selected = None
        async with self.database.connection() as db, db.execute(query, params) as cursor:
            count = 0
            async for row in cursor:
                if not visible(row[2]):
                    continue
                count += 1
                if rng.choice(range(count)) == 0:
                    selected = Quote(*row)
        return selected

    async def delete(self, guild_id, quote_id, author_id):
        query = "DELETE FROM quotes WHERE guild_id=? AND id=?"
        params = [guild_id, quote_id]
        if author_id is not None:
            query += " AND author_id=?"
            params.append(author_id)
        async with self.database.connection() as db:
            cursor = await db.execute(query, params)
            return cursor.rowcount > 0
