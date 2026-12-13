import json
from datetime import UTC, datetime, timedelta


def _utc(value):
    return value.astimezone(UTC).isoformat()


class SQLiteDeals:
    def __init__(self, database):
        self.database = database

    async def _one(self, sql, args=()):
        async with self.database.connection() as db, db.execute(sql, args) as cursor:
            return await cursor.fetchone()

    async def checked_at(self):
        row = await self._one("SELECT checked_at FROM deals_check WHERE id=1")
        return datetime.fromisoformat(row[0]) if row else None

    async def check(self, now):
        async with self.database.transaction() as db:
            await db.execute("INSERT OR REPLACE INTO deals_check VALUES (1, ?)", (_utc(now),))
            cutoff = _utc(now - timedelta(days=30))
            await db.execute("DELETE FROM deals_alerts WHERE created_at < ?", (cutoff,))
            await db.execute("DELETE FROM deals_titles WHERE checked_at < ?", (cutoff,))

    async def digest(self, guild, platform):
        row = await self._one(
            "SELECT product_ids FROM deals_digest WHERE guild_id=? AND platform=?",
            (guild, platform),
        )
        return json.loads(row[0]) if row else None

    async def save_digest(self, guild, platform, ids, now):
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT OR REPLACE INTO deals_digest VALUES (?, ?, ?, ?)",
                (guild, platform, json.dumps(ids), _utc(now)),
            )

    async def set_alerts(self, guild, user, enabled):
        async with self.database.transaction() as db:
            if enabled:
                await db.execute(
                    "DELETE FROM deals_optout WHERE guild_id=? AND user_id=?", (guild, user)
                )
            else:
                await db.execute("INSERT OR IGNORE INTO deals_optout VALUES (?, ?)", (guild, user))

    async def can_alert(self, guild, user, platform, key):
        row = await self._one(
            "SELECT 1 FROM deals_optout WHERE guild_id=? AND user_id=? UNION ALL "
            "SELECT 1 FROM deals_alerts WHERE guild_id=? AND user_id=? "
            "AND platform=? AND deal_key=? LIMIT 1",
            (guild, user, guild, user, platform, key),
        )
        return row is None

    async def save_alerts(self, user, items, now):
        async with self.database.transaction() as db:
            await db.executemany(
                "INSERT OR IGNORE INTO deals_alerts VALUES (?, ?, ?, ?, ?)",
                [
                    (guild, user, deal.platform, f"{deal.product_id}:{deal.price}", _utc(now))
                    for guild, deal in items
                ],
            )

    async def title(self, platform, key):
        return await self._one(
            "SELECT product_id, name FROM deals_titles WHERE platform=? AND name_key=?",
            (platform, key),
        )

    async def save_title(self, platform, key, result, now):
        product, name = result if result else (None, None)
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT OR REPLACE INTO deals_titles VALUES (?, ?, ?, ?, ?)",
                (platform, key, product, name, _utc(now)),
            )
