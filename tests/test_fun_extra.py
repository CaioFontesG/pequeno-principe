from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from pequeno_principe.domain.fun_extra import matches, valid_quote
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.fun_extra import SQLiteFunExtra
from pequeno_principe.infra.providers import SystemClock, SystemRandomProvider
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.services.fun_extra import FunExtraService


def test_matching_and_quote_filter():
    assert matches("ação legal", "Uma AÇÃO LEGAL!")
    assert not matches("casa", "casamento")
    assert valid_quote("Uma frase antiga e interessante!")
    assert not valid_quote("Veja https://example.com agora mesmo")
    assert not valid_quote("Olá <@123>, que dia bonito hoje!")


def test_game_cooldowns_are_scoped_and_use_injected_clock():
    class Clock:
        now_value = datetime(2026, 1, 1, tzinfo=UTC)

        def now(self):
            return self.now_value

    clock = Clock()
    service = FunExtraService(None, ZoneInfo("UTC"), clock, SystemRandomProvider())
    assert service.start_game(1, 10, 100)
    assert not service.start_game(1, 11, 100)
    assert not service.start_game(1, 10, 101)
    assert service.start_game(2, 10, 100)
    clock.now_value += timedelta(seconds=30)
    assert service.start_game(1, 10, 100)


async def test_responses_and_atomic_rewards(tmp_path):
    db = Database(tmp_path / "fun.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteFunExtra(db)
        service = FunExtraService(repo, ZoneInfo("UTC"), SystemClock(), SystemRandomProvider())
        assert await service.add(1, "Café", "Oi")
        assert not await service.add(1, "cafe", "Outro")
        assert await service.response(1, 2, "CAFÉ!") == "Oi"
        assert await service.response(1, 2, "cafe") is None
        assert await service.response(1, 3, "cafe") == "Oi"
        assert await service.response(2, 3, "cafe") is None
        assert await service.remove(1, "cafe")
        assert await service.list(1) == []
        assert await repo.reward(1, 4, "2026-01-01", 1000)
        assert not await repo.reward(1, 4, "2026-01-01", 1010)
        for i in range(1, 10):
            assert await repo.reward(1, 4, "2026-01-01", 1000 + 60 * i)
        assert not await repo.reward(1, 4, "2026-01-01", 2000)
        assert await repo.reward(1, 4, "2026-01-02", 2000)
        assert await SQLiteWalletRepository(db).balance(1, 4) == 110
        assert await SQLiteWalletRepository(db).balance(2, 4) == 0
    finally:
        await db.close()
