from types import SimpleNamespace

import pytest

from pequeno_principe.bot.features.fun import audience_can_see_source
from pequeno_principe.domain.fun import Quote, parse_dice
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.quotes import SQLiteQuotes
from pequeno_principe.services.fun import FunService


class FirstRandom:
    def choice(self, values):
        return values[0]


def test_audience_visibility_fails_closed():
    members = [SimpleNamespace(id=1), SimpleNamespace(id=2)]
    guild = SimpleNamespace(chunked=True, member_count=2, members=members)

    class Channel:
        def __init__(self, viewers):
            self.viewers = viewers

        def permissions_for(self, member):
            return SimpleNamespace(view_channel=member.id in self.viewers)

    private, public = Channel({1}), Channel({1, 2})
    assert not audience_can_see_source(guild, private, public)
    assert audience_can_see_source(guild, public, private)
    assert not audience_can_see_source(guild, None, private)
    guild.chunked = False
    assert not audience_can_see_source(guild, public, private)
    guild.chunked = True
    guild.member_count = 3
    assert not audience_can_see_source(guild, public, private)


def test_thread_access_is_not_assumed():
    from unittest.mock import Mock

    import discord

    guild = SimpleNamespace(chunked=True, member_count=0, members=[])
    thread = Mock(spec=discord.Thread)
    assert not audience_can_see_source(guild, thread, object())
    assert not audience_can_see_source(guild, object(), thread)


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
        assert await repo.random(1, 4, FirstRandom(), lambda _: False) is None
        assert await repo.random(2, None, FirstRandom()) is None
        assert await repo.get(2, saved.id) is None
        assert not await repo.delete(1, saved.id, 5)
        assert await repo.delete(1, saved.id, 4)
        assert await repo.get(1, saved.id) is None
    finally:
        await db.close()
