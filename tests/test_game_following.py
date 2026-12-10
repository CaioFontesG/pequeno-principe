import asyncio
from datetime import UTC, datetime

import pytest

from pequeno_principe.domain.game_following import normalize_name
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_following import SQLiteGameFollowing
from pequeno_principe.services.game_following import GameFollowingService


class Clock:
    def now(self):
        return datetime(2025, 1, 1, tzinfo=UTC)


def test_normalization_and_validation():
    assert normalize_name("  Pokémon   GO ")[0] == normalize_name("pokemon go")[0]
    for name in (" ", "x" * 61, "abc\x00"):
        with pytest.raises(ValueError):
            normalize_name(name)


async def test_following_cooldowns_and_guild_isolation(tmp_path):
    db = Database(tmp_path / "games.db")
    await db.open()
    try:
        await db.migrate()
        repo = SQLiteGameFollowing(db)
        service = GameFollowingService(repo, Clock())
        assert await service.follow(1, 10, "Pokémon") == "ok"
        assert await service.follow(1, 10, "POKEMON") == "already"
        assert await service.follow(1, 11, "pokemon") == "ok"
        assert await service.follow(2, 11, "pokemon") == "ok"
        assert await repo.followers(1, "pokemon") == [10, 11]
        results = await asyncio.gather(
            service.claim(1, 10, "pokemon"), service.claim(1, 11, "pokemon")
        )
        assert sorted(results) == [0, 600]
        assert await service.claim(2, 10, "pokemon") == 0
        assert await service.follow(1, 12, "Outro") == "ok"
        assert await service.claim(1, 10, "outro") == 600
        await repo.remove_member(1, 11)
        assert await repo.followers(1, "pokemon") == [10]
        assert await repo.followers(2, "pokemon") == [11]
        assert await service.leave(1, 10, "POKÉMON")
        assert not await service.leave(1, 10, "pokemon")
    finally:
        await db.close()
