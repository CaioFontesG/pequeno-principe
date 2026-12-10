from pequeno_principe.infra.wallet import SQLiteWalletRepository


class SQLiteGameEscrows:
    def __init__(self, database):
        self.database = database

    async def reserve(self, guild_id, first, second, amount):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "INSERT INTO game_escrows (guild_id, first_id, second_id, amount) "
                "VALUES (?, ?, ?, ?)",
                (guild_id, first, second, amount),
            )
            game_id = cursor.lastrowid
            for user in (first, second):
                await SQLiteWalletRepository.reserve_in(
                    db, guild_id, f"game:{game_id}", user, amount, "Aposta em jogo"
                )
            return game_id

    async def _settle(self, db, guild_id, game_id, winner):
        async with db.execute(
            "SELECT first_id, second_id, amount FROM game_escrows "
            "WHERE guild_id=? AND id=? AND status='active'",
            (guild_id, game_id),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return False
        first, second, amount = row
        if winner is not None and winner not in (first, second):
            raise ValueError("Vencedor inválido.")
        payouts = {first: amount, second: amount} if winner is None else {winner: 2 * amount}
        await SQLiteWalletRepository.settle_in(
            db, guild_id, f"game:{game_id}", payouts, "Resultado do jogo"
        )
        await db.execute("UPDATE game_escrows SET status='finished' WHERE id=?", (game_id,))
        return True

    async def settle(self, guild_id, game_id, winner):
        async with self.database.transaction() as db:
            return await self._settle(db, guild_id, game_id, winner)

    async def recover(self):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT guild_id, id FROM game_escrows WHERE status='active'"
            ) as cursor:
                rows = await cursor.fetchall()
            for guild_id, game_id in rows:
                await self._settle(db, guild_id, game_id, None)
