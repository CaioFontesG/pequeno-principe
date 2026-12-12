import time

from pequeno_principe.domain.bet import Bet
from pequeno_principe.domain.betting import parimutuel_payout
from pequeno_principe.infra.wallet import SQLiteWalletRepository


class SQLiteBettingRepository:
    def __init__(self, database, *, clock=time.time):
        self.database = database
        self.clock = clock

    async def _get(self, db, guild_id, bet_id):
        async with db.execute(
            "SELECT * FROM bets WHERE guild_id=? AND id=?", (guild_id, bet_id)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            raise ValueError("Não encontrei essa aposta neste servidor.")
        async with db.execute(
            "SELECT user_id, side, amount FROM bet_stakes WHERE bet_id=?", (bet_id,)
        ) as cursor:
            stakes = {user: (side, amount) for user, side, amount in await cursor.fetchall()}
        return Bet(*row, stakes)

    async def get(self, guild_id, bet_id):
        async with self.database.connection() as db:
            return await self._get(db, guild_id, bet_id)

    async def create(self, guild_id, creator_id, question, a, b):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "INSERT INTO bets (guild_id, creator_id, question, side_a, side_b) "
                "VALUES (?, ?, ?, ?, ?)",
                (guild_id, creator_id, question, a, b),
            )
            return await self._get(db, guild_id, cursor.lastrowid)

    async def list_open(self, guild_id, page=1):
        async with self.database.connection() as db:
            async with db.execute(
                "SELECT id FROM bets WHERE guild_id=? AND status='open' "
                "ORDER BY id DESC LIMIT 10 OFFSET ?",
                (guild_id, (page - 1) * 10),
            ) as cursor:
                ids = [row[0] for row in await cursor.fetchall()]
            return [await self._get(db, guild_id, bet_id) for bet_id in ids]

    async def set_message(self, guild_id, bet_id, channel, message):
        async with self.database.transaction() as db:
            await db.execute(
                "UPDATE bets SET channel_id=?, message_id=? WHERE guild_id=? AND id=?",
                (channel, message, guild_id, bet_id),
            )

    async def join(self, guild_id, bet_id, user, side, amount):
        async with self.database.transaction() as db:
            bet = await self._get(db, guild_id, bet_id)
            async with db.execute(
                "SELECT closes_at FROM auto_bets WHERE bet_id=? AND guild_id=?",
                (bet_id, guild_id),
            ) as cursor:
                automatic = await cursor.fetchone()
            if automatic:
                if self.clock() >= automatic[0]:
                    raise ValueError("O prazo para apostar nesta partida terminou.")
                async with db.execute(
                    "SELECT 1 FROM auto_bet_players WHERE bet_id=? AND user_id=?",
                    (bet_id, user),
                ) as cursor:
                    if await cursor.fetchone():
                        raise ValueError("Você está nessa partida, não pode apostar nela.")
            if bet.status != "open":
                raise ValueError("Essa aposta não está mais aberta.")
            if user in bet.stakes and bet.stakes[user][0] != side:
                raise ValueError("Você já escolheu o outro lado dessa aposta.")
            if user not in bet.stakes and len(bet.stakes) >= 100:
                raise ValueError("Essa aposta já chegou ao limite de 100 participantes.")
            if sum(value for _, value in bet.stakes.values()) + amount > 2**63 - 1:
                raise ValueError("O pote atingiu o limite de moedas.")
            await SQLiteWalletRepository.reserve_in(
                db, guild_id, f"bet:{bet_id}", user, amount, "Aposta"
            )
            await db.execute(
                "INSERT INTO bet_stakes VALUES (?, ?, ?, ?) "
                "ON CONFLICT (bet_id, user_id) DO UPDATE SET amount=amount+excluded.amount",
                (bet_id, user, side, amount),
            )
            return await self._get(db, guild_id, bet_id)

    async def transition(self, guild_id, bet_id, user, manager, action):
        async with self.database.transaction() as db:
            bet = await self._get(db, guild_id, bet_id)
            if user != bet.creator_id and not manager:
                raise ValueError("Só quem criou a aposta ou gerencia o servidor pode fazer isso.")
            if action == "close":
                if bet.status != "open":
                    raise ValueError("Essa aposta não está aberta.")
                status = "closed"
            else:
                if bet.status not in ("open", "closed") or (
                    action in ("0", "1") and bet.status != "closed"
                ):
                    raise ValueError(
                        "Feche a aposta antes de resolver; apostas finalizadas não podem mudar."
                    )
                payouts = (
                    (
                        {user: amount for user, (_, amount) in bet.stakes.items()}
                        if action == "cancel"
                        else parimutuel_payout(bet.stakes, int(action))
                    )
                    if bet.stakes
                    else {}
                )
                if payouts:
                    await SQLiteWalletRepository.settle_in(
                        db, guild_id, f"bet:{bet_id}", payouts, "Resultado da aposta"
                    )
                status = "cancelled" if action == "cancel" else f"resolved_{action}"
            await db.execute(
                "UPDATE bets SET status=? WHERE guild_id=? AND id=?", (status, guild_id, bet_id)
            )
            return await self._get(db, guild_id, bet_id)
