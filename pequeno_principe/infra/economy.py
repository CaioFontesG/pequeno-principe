from datetime import date, timedelta

from pequeno_principe.domain.economy import MessageReward, VoiceReward, daily_reward, level
from pequeno_principe.infra.wallet import SQLiteWalletRepository


class SQLiteEconomyRepository:
    def __init__(self, database):
        self.database = database

    async def apply(self, rows):
        ups = []
        async with self.database.transaction() as db:
            for guild, user, day, messages, rewarded, seconds, eligible in rows:
                await db.execute(
                    "INSERT OR IGNORE INTO economy_users (guild_id, user_id) VALUES (?, ?)",
                    (guild, user),
                )
                async with db.execute(
                    "SELECT xp FROM economy_users WHERE guild_id=? AND user_id=?", (guild, user)
                ) as cursor:
                    old_xp = (await cursor.fetchone())[0]
                async with db.execute(
                    "SELECT eligible_seconds FROM economy_days "
                    "WHERE guild_id=? AND user_id=? AND day=?",
                    (guild, user, day),
                ) as cursor:
                    previous = await cursor.fetchone()
                old_seconds = previous[0] if previous else 0
                voice = VoiceReward().calculate((old_seconds + eligible) // 60 - old_seconds // 60)
                message = MessageReward().calculate(rewarded)
                xp, coins = voice.xp + message.xp, voice.coins + message.coins
                await db.execute(
                    "INSERT INTO economy_days VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(guild_id,user_id,day) DO UPDATE SET "
                    "messages=messages+excluded.messages, "
                    "voice_seconds=voice_seconds+excluded.voice_seconds, "
                    "eligible_seconds=eligible_seconds+excluded.eligible_seconds, "
                    "xp=xp+excluded.xp",
                    (guild, user, day, messages, seconds, eligible, xp),
                )
                await db.execute(
                    "UPDATE economy_users SET xp=xp+? WHERE guild_id=? AND user_id=?",
                    (xp, guild, user),
                )
                if coins:
                    await SQLiteWalletRepository.apply_balance_change(
                        db, guild, user, coins, "Recompensa de atividade"
                    )
                if level(old_xp + xp) > level(old_xp):
                    ups.append((guild, user, level(old_xp + xp)))
        return ups

    async def daily(self, guild_id, user_id, day):
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT OR IGNORE INTO economy_users (guild_id,user_id) VALUES (?,?)",
                (guild_id, user_id),
            )
            async with db.execute(
                "SELECT last_daily, streak FROM economy_users WHERE guild_id=? AND user_id=?",
                (guild_id, user_id),
            ) as cursor:
                last, streak = await cursor.fetchone()
            if last and last >= day:
                return False, streak, 0
            streak = (
                streak + 1
                if last == (date.fromisoformat(day) - timedelta(days=1)).isoformat()
                else 1
            )
            amount = daily_reward(streak)
            await db.execute(
                "UPDATE economy_users SET last_daily=?, streak=? WHERE guild_id=? AND user_id=?",
                (day, streak, guild_id, user_id),
            )
            await SQLiteWalletRepository.apply_balance_change(
                db, guild_id, user_id, amount, "Recompensa diária"
            )
            return True, streak, amount

    async def profile(self, guild_id, user_id):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT xp, streak FROM economy_users WHERE guild_id=? AND user_id=?",
                (guild_id, user_id),
            ) as cursor,
        ):
            return await cursor.fetchone() or (0, 0)

    async def ranking(self, guild_id, kind, since):
        queries = {
            "xp": "SELECT user_id, xp FROM economy_users WHERE guild_id=? AND xp>0 "
            "ORDER BY xp DESC, user_id LIMIT 10",
            "moedas": "SELECT user_id, balance FROM wallets WHERE guild_id=? AND balance>0 "
            "ORDER BY balance DESC, user_id LIMIT 10",
            "semana": "SELECT user_id, sum(xp) AS total FROM economy_days "
            "WHERE guild_id=? AND day>=? GROUP BY user_id HAVING total>0 "
            "ORDER BY total DESC, user_id LIMIT 10",
        }
        async with (
            self.database.connection() as db,
            db.execute(
                queries[kind], (guild_id, since) if kind == "semana" else (guild_id,)
            ) as cursor,
        ):
            return await cursor.fetchall()
