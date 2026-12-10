from pequeno_principe.domain.game_following import COOLDOWN, MAX_FOLLOWERS, MAX_GAMES
from pequeno_principe.infra.database import Database


class SQLiteGameFollowing:
    def __init__(self, database: Database):
        self.database = database

    async def follow(self, guild, user, key, name):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT 1 FROM followed_games WHERE guild_id=? AND game_key=?", (guild, key)
            ) as c:
                exists = await c.fetchone()
            if not exists:
                async with db.execute(
                    "SELECT COUNT(*) FROM followed_games WHERE guild_id=?", (guild,)
                ) as c:
                    if (await c.fetchone())[0] >= MAX_GAMES:
                        return "games_limit"
                await db.execute(
                    "INSERT INTO followed_games(guild_id, game_key, name) VALUES (?, ?, ?)",
                    (guild, key, name),
                )
            async with db.execute(
                "SELECT user_id FROM game_followers WHERE guild_id=? AND game_key=?", (guild, key)
            ) as c:
                ids = [row[0] for row in await c.fetchall()]
            if user in ids:
                return "already"
            if len(ids) >= MAX_FOLLOWERS:
                return "followers_limit"
            await db.execute("INSERT INTO game_followers VALUES (?, ?, ?)", (guild, key, user))
            return "ok"

    async def leave(self, guild, user, key):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "DELETE FROM game_followers WHERE guild_id=? AND game_key=? AND user_id=?",
                (guild, key, user),
            )
            return cursor.rowcount > 0

    async def list_games(self, guild):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT g.game_key, g.name, COUNT(f.user_id) FROM followed_games g "
                "LEFT JOIN game_followers f ON f.guild_id=g.guild_id AND f.game_key=g.game_key "
                "WHERE g.guild_id=? GROUP BY g.game_key ORDER BY g.name COLLATE NOCASE",
                (guild,),
            ) as c,
        ):
            return await c.fetchall()

    async def followers(self, guild, key):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT user_id FROM game_followers WHERE guild_id=? AND game_key=? "
                "ORDER BY user_id",
                (guild, key),
            ) as c,
        ):
            return [row[0] for row in await c.fetchall()]

    async def remove_member(self, guild, user):
        async with self.database.transaction() as db:
            await db.execute(
                "DELETE FROM game_followers WHERE guild_id=? AND user_id=?", (guild, user)
            )
            await db.execute(
                "DELETE FROM game_callers WHERE guild_id=? AND user_id=?", (guild, user)
            )

    async def claim(self, guild, user, key, now):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT last_call FROM followed_games WHERE guild_id=? AND game_key=?", (guild, key)
            ) as c:
                game = await c.fetchone()
            if game is None:
                return -1
            await db.execute("DELETE FROM game_callers WHERE last_call <= ?", (now - COOLDOWN,))
            async with db.execute(
                "SELECT last_call FROM game_callers WHERE guild_id=? AND user_id=?", (guild, user)
            ) as c:
                caller = await c.fetchone()
            wait = max(
                0,
                game[0] + COOLDOWN - now if game[0] else 0,
                caller[0] + COOLDOWN - now if caller else 0,
            )
            if wait:
                return wait
            await db.execute(
                "UPDATE followed_games SET last_call=? WHERE guild_id=? AND game_key=?",
                (now, guild, key),
            )
            await db.execute(
                "INSERT INTO game_callers VALUES (?, ?, ?) ON CONFLICT(guild_id, user_id) "
                "DO UPDATE SET last_call=excluded.last_call",
                (guild, user, now),
            )
            return 0
