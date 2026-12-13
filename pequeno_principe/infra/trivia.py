from pequeno_principe.domain.trivia import Question
from pequeno_principe.infra.wallet import SQLiteWalletRepository


class SQLiteTrivia:
    def __init__(self, database):
        self.database = database

    async def random_question(self, guild_id):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT * FROM trivia_questions WHERE guild_id IS NULL OR guild_id=? "
                "ORDER BY random() LIMIT 1",
                (guild_id,),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return Question(row[0], row[1], row[2], row[3], tuple(row[4:8]))

    async def add(self, guild_id, user_id, values):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT count(*) FROM trivia_questions WHERE guild_id=?", (guild_id,)
            ) as cursor:
                if (await cursor.fetchone())[0] >= 500:
                    raise ValueError("Este servidor já tem 500 perguntas.")
            cursor = await db.execute(
                "INSERT INTO trivia_questions (guild_id, creator_id, question, correct, "
                "wrong1, wrong2, wrong3) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (guild_id, user_id, *values),
            )
            return cursor.lastrowid

    async def list_owned(self, guild_id, user_id, manager):
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT id, question FROM trivia_questions WHERE guild_id=? "
                "AND (creator_id=? OR ?) ORDER BY id DESC LIMIT 500",
                (guild_id, user_id, manager),
            ) as cursor,
        ):
            return await cursor.fetchall()

    async def remove(self, guild_id, question_id, user_id, manager):
        async with self.database.transaction() as db:
            cursor = await db.execute(
                "DELETE FROM trivia_questions WHERE guild_id=? AND id=? AND (creator_id=? OR ?)",
                (guild_id, question_id, user_id, manager),
            )
            return cursor.rowcount == 1

    async def reward(self, guild_id, user_id, day):
        async with self.database.transaction() as db:
            async with db.execute(
                "SELECT day, count FROM trivia_rewards WHERE guild_id=? AND user_id=?",
                (guild_id, user_id),
            ) as cursor:
                row = await cursor.fetchone()
            if row and row[0] == day and row[1] >= 10:
                return False
            count = row[1] + 1 if row and row[0] == day else 1
            await db.execute(
                "INSERT INTO trivia_rewards VALUES (?, ?, ?, ?) "
                "ON CONFLICT(guild_id,user_id) DO UPDATE SET "
                "day=excluded.day, count=excluded.count",
                (guild_id, user_id, day, count),
            )
            await SQLiteWalletRepository.apply_balance_change(db, guild_id, user_id, 10, "trivia")
            return True
