from pequeno_principe.domain.auto_betting import AutoBet


class SQLiteAutoBetRepository:
    def __init__(self, database):
        self.database = database

    async def create(self, market, creator_id, question, players):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT 1 FROM game_links WHERE guild_id=? AND user_id=? AND game=? "
                "AND puuid=? AND platform=?",
                (market.guild_id, market.user_id, market.game, market.puuid, market.platform),
            ) as cursor:
                if not await cursor.fetchone():
                    return None
            async with db.execute(
                "SELECT 1 FROM auto_bets WHERE guild_id=? AND game=? AND match_id=?",
                (market.guild_id, market.game, market.match_id),
            ) as cursor:
                if await cursor.fetchone():
                    return None
            cursor = await db.execute(
                "INSERT INTO bets (guild_id, creator_id, question, side_a, side_b) "
                "VALUES (?, ?, ?, 'Sim', 'Não')",
                (market.guild_id, creator_id, question),
            )
            bet_id = cursor.lastrowid
            await db.execute(
                "INSERT INTO auto_bets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                (
                    bet_id,
                    market.guild_id,
                    market.game,
                    market.user_id,
                    market.puuid,
                    market.platform,
                    market.match_id,
                    market.closes_at,
                    market.give_up_at,
                ),
            )
            await db.executemany(
                "INSERT INTO auto_bet_players VALUES (?, ?)",
                [(bet_id, user) for user in players],
            )
            return AutoBet(
                bet_id,
                market.guild_id,
                market.game,
                market.user_id,
                market.puuid,
                market.platform,
                market.match_id,
                market.closes_at,
                market.give_up_at,
            )

    async def pending(self):
        async with (
            self.database.connection() as db,
            db.execute("SELECT * FROM auto_bets WHERE resolved=0 ORDER BY bet_id") as cursor,
        ):
            return [AutoBet(*row) for row in await cursor.fetchall()]

    async def mark_resolved(self, bet_id):
        async with self.database.transaction() as db:
            await db.execute("UPDATE auto_bets SET resolved=1 WHERE bet_id=?", (bet_id,))
