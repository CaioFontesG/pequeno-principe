from pequeno_principe.domain.stats import Activity


class SQLiteStats:
    def __init__(self, database):
        self.database = database

    async def summary(self, guild_id, start, end, user_id):
        params = (guild_id, start or "0001-01-01", end)
        cte = """WITH totals AS (
            SELECT user_id, SUM(messages) messages, SUM(voice_seconds) voice_seconds
            FROM economy_days WHERE guild_id=? AND day>=? AND day<=?
            GROUP BY user_id HAVING SUM(messages)>0 OR SUM(voice_seconds)>0
        ), ranked AS (
            SELECT *, RANK() OVER (ORDER BY messages DESC) message_rank,
                RANK() OVER (ORDER BY voice_seconds DESC) voice_rank FROM totals
        ) """
        async with self.database.connection() as db:
            async with db.execute(
                cte + "SELECT COALESCE(SUM(messages),0), "
                "COALESCE(SUM(voice_seconds),0) FROM totals",
                params,
            ) as cur:
                total = await cur.fetchone()
            tops = []
            for column in ("messages", "voice_seconds"):
                async with db.execute(
                    cte + f"SELECT user_id,messages,voice_seconds FROM ranked "
                    f"WHERE {column}>0 ORDER BY {column} DESC,user_id LIMIT 5",
                    params,
                ) as cur:
                    tops.append([Activity(*row) for row in await cur.fetchall()])
            async with db.execute(
                cte + "SELECT messages,voice_seconds,message_rank,voice_rank "
                "FROM ranked WHERE user_id=?",
                (*params, user_id),
            ) as cur:
                person = await cur.fetchone()
        return total, tops, person

    async def days(self, guild_id, user_id, start, end):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT day,messages,voice_seconds FROM economy_days "
                "WHERE guild_id=? AND user_id=? AND day>=? AND day<=? ORDER BY day",
                (guild_id, user_id, start, end),
            ) as cur,
        ):
            return await cur.fetchall()

    async def quotes(self, guild_id, user_id):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT COUNT(*) FROM quotes WHERE guild_id=? AND author_id=?", (guild_id, user_id)
            ) as cur,
        ):
            return (await cur.fetchone())[0]
