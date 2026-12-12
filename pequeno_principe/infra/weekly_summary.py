from datetime import UTC, datetime

from pequeno_principe.domain.weekly_summary import WeeklyAchievement, WeeklyMatch
from pequeno_principe.infra.database import Database


def stamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


class SQLiteWeeklyRepository:
    def __init__(self, database: Database):
        self.database = database

    async def record(self, matches: list[WeeklyMatch]) -> None:
        async with self.database.transaction() as db:
            await db.executemany(
                "INSERT OR IGNORE INTO weekly_match_results "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        m.guild_id,
                        m.user_id,
                        m.game,
                        m.match_id,
                        m.queue,
                        m.success,
                        m.placement,
                        m.main_choice,
                        m.pentas,
                        m.points_change,
                        stamp(m.played_at),
                    )
                    for m in matches
                ],
            )

    async def guilds(self, start: datetime, end: datetime) -> list[int]:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT guild_id FROM weekly_match_results WHERE played_at >= ? AND played_at < ? "
                "UNION SELECT guild_id FROM achievement_events "
                "WHERE occurred_at >= ? AND occurred_at < ? "
                "AND kind = 'achievement' AND platform IN ('xbox', 'steam')",
                (stamp(start), stamp(end), stamp(start), stamp(end)),
            ) as cursor,
        ):
            return [row[0] for row in await cursor.fetchall()]

    async def matches(self, guild: int, start: datetime, end: datetime) -> list[WeeklyMatch]:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT * FROM weekly_match_results "
                "WHERE guild_id = ? AND played_at >= ? AND played_at < ?",
                (guild, stamp(start), stamp(end)),
            ) as cursor,
        ):
            rows = await cursor.fetchall()
        return [WeeklyMatch(*row[:-1], datetime.fromisoformat(row[-1])) for row in rows]

    async def achievements(
        self, guild: int, start: datetime, end: datetime
    ) -> list[WeeklyAchievement]:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT user_id, platform, title_name, name, points, rarity_percentage "
                "FROM achievement_events WHERE guild_id = ? "
                "AND occurred_at >= ? AND occurred_at < ? "
                "AND kind = 'achievement' AND platform IN ('xbox', 'steam')",
                (guild, stamp(start), stamp(end)),
            ) as cursor,
        ):
            return [WeeklyAchievement(*row) for row in await cursor.fetchall()]

    async def delivered(self, guild: int, year: int, week: int) -> bool:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT 1 FROM weekly_summary_deliveries "
                "WHERE guild_id = ? AND iso_year = ? AND iso_week = ?",
                (guild, year, week),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def mark_delivered(self, guild: int, year: int, week: int) -> None:
        async with self.database.connection() as db:
            await db.execute(
                "INSERT OR IGNORE INTO weekly_summary_deliveries VALUES (?, ?, ?)",
                (guild, year, week),
            )

    async def prune(self, before: datetime) -> None:
        async with self.database.connection() as db:
            await db.execute(
                "DELETE FROM weekly_match_results WHERE played_at < ?", (stamp(before),)
            )
