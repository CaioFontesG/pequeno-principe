import asyncio
from datetime import UTC, datetime

import pytest

from pequeno_principe.domain.trivia import Question, TriviaGame
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.trivia import SQLiteTrivia
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.channel_games import ChannelGames
from pequeno_principe.services.trivia import TriviaService


def test_game_and_registry():
    question = Question(1, None, None, "Teste", ("a", "b", "c", "d"))
    game = TriviaGame(question)
    registry = ChannelGames(limit=1)
    assert registry.start(1, 2, game, 60)
    assert not registry.start(1, 2, TriviaGame(question), 60)
    assert game.play(10, 0)
    assert not game.play(10, 1)
    assert registry.finish(1, 2, game) == [10]
    assert not game.play(11, 0)
    assert registry.start(2, 2, TriviaGame(question), 60)


async def test_questions_and_atomic_daily_reward(tmp_path):
    db = Database(tmp_path / "trivia.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteTrivia(db)
        async with (
            db.connection() as conn,
            conn.execute("SELECT count(*) FROM trivia_questions WHERE guild_id IS NULL") as cursor,
        ):
            assert (await cursor.fetchone())[0] >= 60
        identifier = await repo.add(1, 10, ["Pergunta?", "A", "B", "C", "D"])
        assert await repo.list_owned(1, 10, False) == [(identifier, "Pergunta?")]
        assert not await repo.list_owned(2, 10, True)
        assert not await repo.remove(1, identifier, 11, False)
        assert not await repo.remove(2, identifier, 10, True)
        results = await asyncio.gather(*(repo.reward(1, 10, "2026-01-01") for _ in range(20)))
        assert sum(results) == 10
        assert await SQLiteWalletRepository(db).balance(1, 10) == 100
        assert await repo.reward(2, 10, "2026-01-01")
        assert await repo.reward(1, 10, "2026-01-02")
        assert await repo.remove(1, identifier, 11, True)
    finally:
        await db.close()


async def test_service_creator_and_validation(tmp_path):
    db = Database(tmp_path / "trivia.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteTrivia(db)

        class Clock:
            def now(self):
                return datetime(2026, 1, 1, tzinfo=UTC)

        service = TriviaService(repo, ChannelGames(), Clock(), UTC)
        with pytest.raises(ValueError):
            await service.add(1, 1, ["P", "A", "a", "C", "D"])
        game = TriviaGame(Question(1, 1, 1, "P", ("A", "B", "C", "D")))
        service.games.start(1, 2, game, 60)
        game.play(1, 0)
        game.play(2, 0)
        assert await service.finish(1, 2, game) == ([1, 2], [2])
        assert await SQLiteWalletRepository(db).balance(1, 1) == 0
    finally:
        await db.close()
