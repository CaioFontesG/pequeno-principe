import asyncio
from datetime import UTC, datetime

import pytest

from pequeno_principe.domain.word_games import WordGame, normalize, score
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.infra.word_games import SQLiteWordRewards
from pequeno_principe.infra.word_lists import load_words
from pequeno_principe.services.channel_games import ChannelGames
from pequeno_principe.services.word_games import WordGames


def test_words_and_repeated_letters():
    words = load_words()
    assert len(words["forca"]) >= 300
    assert len(words["termo"]) >= 400
    assert all(len(w) == 5 and w.isalpha() for w in words["termo"])
    assert score("arara", "amora") == (2, 0, 0, 2, 2)
    assert score("sagaz", "assas") == (1, 1, 0, 2, 0)
    assert score("avião", "aviao") == (2, 2, 2, 2, 2)
    assert normalize("AÇÚCAR") == "acucar"


def test_hangman_and_expiry():
    registry = ChannelGames()
    game = WordGame("forca", "ação", 1)
    assert registry.start(1, 2, game, 10)
    game.play(2, "a")
    game.play(3, "ç")
    assert game.play(4, "acao")
    assert game.winner == 4
    registry.finish(1, 2, game)
    assert registry.start(1, 2, WordGame("termo", "pão", 1), -1)
    assert registry.get(1, 2) is None
    assert registry.get(2, 2) is None


async def test_service_and_rewards(tmp_path):
    db = Database(tmp_path / "words.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteWordRewards(db)
        results = await asyncio.gather(
            *(repo.reward(1, 2, "2026-01-01", "termo") for _ in range(20))
        )
        assert sum(results) == 10
        assert await SQLiteWalletRepository(db).balance(1, 2) == 100
        assert await repo.reward(2, 2, "2026-01-01", "termo")
        assert await repo.reward(1, 2, "2026-01-02", "termo")

        class Clock:
            def now(self):
                return datetime(2026, 1, 3, tzinfo=UTC)

        class Random:
            def choice(self, values):
                return values[0]

        service = WordGames(
            ChannelGames(), repo, {"termo": ["maçã"], "forca": ["ação"]}, Clock(), UTC, Random()
        )
        game = service.start(1, 5, 4, "forca")
        assert not service.start(1, 5, 4, "forca")
        with pytest.raises(ValueError):
            await service.play(1, 5, 3, "!")
        result, rewarded = await service.play(1, 5, 3, "acao")
        assert result is game and rewarded and result.winner == 3
        assert service.games.get(1, 5) is None
    finally:
        await db.close()
