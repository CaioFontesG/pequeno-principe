import pytest

from pequeno_principe.domain.fun import Quote, parse_dice
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.quotes import SQLiteQuotes
from pequeno_principe.services.fun import FunService


class FirstRandom:
    def choice(self, values):
        return values[0]


def test_dice_limits_and_roll():
    assert parse_dice("2d6+1") == (2, 6, 1)
    assert FunService(None, FirstRandom()).roll("2d6-1") == ([1, 1], -1, 1)
    for value in ("0d6", "21d6", "1d1", "1d1001", "1d6+1001", "1d6 lixo"):
        with pytest.raises(ValueError):
            parse_dice(value)


async def test_quotes_are_unique_scoped_and_removable(tmp_path):
    db = Database(tmp_path / "quotes.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteQuotes(db)
        service = FunService(repo, FirstRandom())
        quote = Quote(0, 1, 2, 3, 4, "Autor", "Olá")
        saved = await service.save(quote)
        assert saved and saved.id
        assert await service.save(quote) is None
        assert await service.save(Quote(0, 1, 2, 5, 4, "Autor", "  ")) is None
        assert await repo.random(1, 4, FirstRandom()) == saved
        assert await repo.random(2, None, FirstRandom()) is None
        assert await repo.get(2, saved.id) is None
        assert not await repo.delete(1, saved.id, 5)
        assert await repo.delete(1, saved.id, 4)
        assert await repo.get(1, saved.id) is None
    finally:
        await db.close()
