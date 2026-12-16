from pequeno_principe.domain.game_events import SnapshotUpdate
from pequeno_principe.domain.game_stats import GameLink, Queue, Rank, RatedRank, RatedTier, Tier
from pequeno_principe.infra.database import Database


class SQLiteGameStats:
    def __init__(self, database: Database):
        self.database = database

    async def _save_rank(self, db, link, queue, rank):
        await db.execute(
            "INSERT INTO game_ranks VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(guild_id,user_id,game,queue) DO UPDATE SET "
            "tier=excluded.tier, division=excluded.division, points=excluded.points",
            (
                link.guild_id,
                link.user_id,
                link.game,
                queue.value,
                rank.tier.value,
                rank.division if isinstance(rank, Rank) else None,
                (rank.points if rank.points is not None else 0)
                if isinstance(rank, Rank)
                else rank.rating,
            ),
        )
        await db.execute(
            "INSERT INTO game_rank_metadata VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(guild_id,user_id,game,queue) DO UPDATE SET "
            "wins=excluded.wins, losses=excluded.losses, points_known=excluded.points_known",
            (
                link.guild_id,
                link.user_id,
                link.game,
                queue.value,
                rank.wins if isinstance(rank, Rank) else None,
                rank.losses if isinstance(rank, Rank) else None,
                int(not isinstance(rank, Rank) or rank.points is not None),
            ),
        )

    async def _current(self, db, link):
        async with db.execute(
            "SELECT 1 FROM game_links WHERE guild_id=? AND user_id=? AND game=? "
            "AND puuid=? AND platform=?",
            (link.guild_id, link.user_id, link.game, link.puuid, link.platform),
        ) as cursor:
            return await cursor.fetchone() is not None

    async def get_collector_snapshot(self, link: GameLink, collector: str) -> str | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT snapshot FROM game_collector_snapshots WHERE guild_id=? AND user_id=? "
                "AND game=? AND collector=?",
                (link.guild_id, link.user_id, link.game, collector),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return row[0] if row else None

    async def save_collector_snapshot(self, link: GameLink, collector: str, snapshot: str) -> None:
        async with self.database.transaction() as db:
            if not await self._current(db, link):
                return
            await db.execute(
                "INSERT INTO game_collector_snapshots VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id,user_id,game,collector) DO UPDATE SET "
                "snapshot=excluded.snapshot",
                (link.guild_id, link.user_id, link.game, collector, snapshot),
            )

    async def save_link(self, link: GameLink) -> None:
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT puuid, platform FROM game_links WHERE guild_id=? AND user_id=? AND game=?",
                (link.guild_id, link.user_id, link.game),
            ) as cursor:
                previous = await cursor.fetchone()
            if previous and tuple(previous) == (link.puuid, link.platform):
                await db.execute(
                    "UPDATE game_links SET name=?, tag=? WHERE guild_id=? AND user_id=? AND game=?",
                    (link.name, link.tag, link.guild_id, link.user_id, link.game),
                )
                if link.zoeira is not None:
                    await db.execute(
                        "INSERT INTO game_event_preferences (guild_id,user_id,game,fun_enabled) "
                        "VALUES (?, ?, ?, ?) ON CONFLICT(guild_id,user_id,game) "
                        "DO UPDATE SET fun_enabled=excluded.fun_enabled",
                        (link.guild_id, link.user_id, link.game, int(link.zoeira)),
                    )
                return
            if previous:
                await db.execute(
                    "DELETE FROM game_links WHERE guild_id=? AND user_id=? AND game=?",
                    (link.guild_id, link.user_id, link.game),
                )
            await db.execute(
                "INSERT INTO game_links (guild_id,user_id,game,name,tag,puuid,platform) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id,user_id,game) DO UPDATE SET name=excluded.name, "
                "tag=excluded.tag, puuid=excluded.puuid, platform=excluded.platform",
                (
                    link.guild_id,
                    link.user_id,
                    link.game,
                    link.name,
                    link.tag,
                    link.puuid,
                    link.platform,
                ),
            )
            await db.execute(
                "INSERT INTO game_event_preferences (guild_id,user_id,game,fun_enabled) "
                "VALUES (?, ?, ?, ?)",
                (link.guild_id, link.user_id, link.game, int(bool(link.zoeira))),
            )

    async def get_link(self, guild_id: int, user_id: int, game: str) -> GameLink | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT l.guild_id,l.user_id,l.game,l.name,l.tag,l.puuid,l.platform, "
                "COALESCE(p.fun_enabled,0),COALESCE(p.loss_streak,0),COALESCE(s.streak,0) "
                "FROM game_links l "
                "LEFT JOIN game_event_preferences p ON p.guild_id=l.guild_id "
                "AND p.user_id=l.user_id AND p.game=l.game "
                "LEFT JOIN tft_first_streaks s ON s.guild_id=l.guild_id "
                "AND s.user_id=l.user_id AND s.game=l.game "
                "WHERE l.guild_id=? AND l.user_id=? AND l.game=?",
                (guild_id, user_id, game),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return GameLink(*row[:7], bool(row[7]), row[8], row[9]) if row else None

    async def delete_link(self, guild_id: int, user_id: int, game: str) -> bool:
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "DELETE FROM game_links WHERE guild_id=? AND user_id=? AND game=?",
                (guild_id, user_id, game),
            )
            return cursor.rowcount == 1

    async def list_links(self, guild_id: int, game: str) -> list[GameLink]:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT l.guild_id,l.user_id,l.game,l.name,l.tag,l.puuid,l.platform, "
                "COALESCE(p.fun_enabled,0),COALESCE(p.loss_streak,0),COALESCE(s.streak,0) "
                "FROM game_links l "
                "LEFT JOIN game_event_preferences p ON p.guild_id=l.guild_id "
                "AND p.user_id=l.user_id AND p.game=l.game "
                "LEFT JOIN tft_first_streaks s ON s.guild_id=l.guild_id "
                "AND s.user_id=l.user_id AND s.game=l.game "
                "WHERE l.guild_id=? AND l.game=? ORDER BY l.user_id",
                (guild_id, game),
            ) as cursor,
        ):
            return [
                GameLink(*row[:7], bool(row[7]), row[8], row[9]) for row in await cursor.fetchall()
            ]

    async def all_links(self, game: str) -> list[GameLink]:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT l.guild_id,l.user_id,l.game,l.name,l.tag,l.puuid,l.platform, "
                "COALESCE(p.fun_enabled,0),COALESCE(p.loss_streak,0),COALESCE(s.streak,0) "
                "FROM game_links l "
                "LEFT JOIN game_event_preferences p ON p.guild_id=l.guild_id "
                "AND p.user_id=l.user_id AND p.game=l.game "
                "LEFT JOIN tft_first_streaks s ON s.guild_id=l.guild_id "
                "AND s.user_id=l.user_id AND s.game=l.game "
                "WHERE l.game=? ORDER BY l.guild_id,l.user_id",
                (game,),
            ) as cursor,
        ):
            return [
                GameLink(*row[:7], bool(row[7]), row[8], row[9]) for row in await cursor.fetchall()
            ]

    async def is_baselined(self, link: GameLink) -> bool:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT baselined FROM game_links WHERE guild_id=? AND user_id=? AND game=?",
                (link.guild_id, link.user_id, link.game),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return bool(row and row[0])

    async def was_match_processed(self, link: GameLink, match_id: str) -> bool:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT 1 FROM game_processed_matches WHERE guild_id=? AND user_id=? "
                "AND game=? AND match_id=?",
                (link.guild_id, link.user_id, link.game, match_id),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def save_snapshot(
        self,
        link: GameLink,
        ranks: dict[Queue, Rank | RatedRank],
        match_ids: list[str],
        update: SnapshotUpdate | None = None,
    ) -> None:
        async with self.database.transaction() as db:
            if not await self._current(db, link):
                return
            if update is not None and update.loss_streak is not None:
                await db.execute(
                    "UPDATE game_event_preferences SET loss_streak=? "
                    "WHERE guild_id=? AND user_id=? AND game=?",
                    (update.loss_streak, link.guild_id, link.user_id, link.game),
                )
            if update is not None and update.first_streak is not None:
                await db.execute(
                    "INSERT INTO tft_first_streaks VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(guild_id,user_id,game) DO UPDATE SET streak=excluded.streak",
                    (link.guild_id, link.user_id, link.game, update.first_streak),
                )
            for queue, rank in ranks.items():
                await self._save_rank(db, link, queue, rank)
            for match_id in reversed(match_ids):
                await db.execute(
                    "INSERT INTO game_processed_matches (guild_id,user_id,game,match_id) "
                    "VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    (link.guild_id, link.user_id, link.game, match_id),
                )
            await db.execute(
                "UPDATE game_links SET baselined=1 WHERE guild_id=? AND user_id=? AND game=?",
                (link.guild_id, link.user_id, link.game),
            )

    async def was_delivered(self, guild_id: int, game: str, key: str) -> bool:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT 1 FROM game_deliveries WHERE guild_id=? AND game=? AND key=?",
                (guild_id, game, key),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def mark_delivered(self, guild_id: int, game: str, key: str) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT INTO game_deliveries VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                (guild_id, game, key),
            )

    async def clear_deliveries(self, guild_id: int, game: str) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "DELETE FROM game_deliveries WHERE guild_id=? AND game=?", (guild_id, game)
            )

    async def save_rank(self, link: GameLink, queue: Queue, rank: Rank | RatedRank) -> None:
        async with self.database.transaction() as db:
            if not await self._current(db, link):
                return
            await self._save_rank(db, link, queue, rank)

    async def get_rank(self, link: GameLink, queue: Queue) -> Rank | RatedRank | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT r.tier, r.division, r.points, m.wins, m.losses, m.points_known "
                "FROM game_ranks r LEFT JOIN game_rank_metadata m "
                "USING (guild_id,user_id,game,queue) "
                "WHERE r.guild_id=? AND r.user_id=? AND r.game=? AND r.queue=?",
                (link.guild_id, link.user_id, link.game, queue.value),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            if not row:
                return None
            if row[0] in RatedTier._value2member_map_:
                return RatedRank(RatedTier(row[0]), row[2])
            return Rank(Tier(row[0]), row[1], row[2] if row[5] != 0 else None, row[3], row[4])

    async def mark_match(self, link: GameLink, match_id: str) -> bool:
        async with self.database.transaction() as db:
            if not await self._current(db, link):
                return False
            cursor = await db.execute(
                "INSERT INTO game_processed_matches (guild_id,user_id,game,match_id) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(guild_id,user_id,game,match_id) DO NOTHING",
                (link.guild_id, link.user_id, link.game, match_id),
            )
            return cursor.rowcount == 1

    async def latest_match(self, link: GameLink) -> str | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT match_id FROM game_processed_matches "
                "WHERE guild_id=? AND user_id=? AND game=? ORDER BY seq DESC LIMIT 1",
                (link.guild_id, link.user_id, link.game),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return row[0] if row else None

    async def set_channel(self, guild_id: int, game: str, channel_id: int) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT INTO game_channels VALUES (?, ?, ?) "
                "ON CONFLICT(guild_id,game) DO UPDATE SET channel_id=excluded.channel_id",
                (guild_id, game, channel_id),
            )

    async def get_channel(self, guild_id: int, game: str) -> int | None:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT channel_id FROM game_channels WHERE guild_id=? AND game=?", (guild_id, game)
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return row[0] if row else None
