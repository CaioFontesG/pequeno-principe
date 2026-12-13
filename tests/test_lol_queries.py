from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.domain.game_stats import GameLink, LiveGame, Mastery
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.ports.game_stats import GameUnavailable
from pequeno_principe.services.lol_queries import LolQueries


async def test_live_games_are_sequential_scoped_and_cached():
    links = [GameLink(1, i, "lol", str(i), "tag", str(i)) for i in (1, 2, 3)]
    repository = SimpleNamespace(list_links=AsyncMock(return_value=links))
    calls = []
    now = [0]

    async def live(puuid, platform):
        calls.append(puuid)
        if puuid == "2":
            return LiveGame(1, 420, (SimpleNamespace(puuid="2", champion="103"),))
        return None

    source = SimpleNamespace(live_game=live, masteries=AsyncMock())
    service = LolQueries(repository, source, source, TtlCache(30, 256, lambda: now[0]))
    result = await service.live_games(1)
    assert [(link.user_id, champion) for link, _, champion in result] == [(2, "103")]
    assert calls == ["1", "2", "3"]
    await service.live_games(1)
    assert calls == ["1", "2", "3"]
    repository.list_links.assert_awaited_with(1, "lol")
    now[0] = 30
    await service.live_games(1)
    assert calls == ["1", "2", "3"] * 2


async def test_mastery_cache_invalidation_and_failures():
    link = GameLink(1, 2, "lol", "Nome", "TAG", "p")
    source = SimpleNamespace(masteries=AsyncMock(return_value=(Mastery(103, 7, 100),)))
    service = LolQueries(SimpleNamespace(), source, source, TtlCache(30, 1))
    assert await service.masteries(link) == (Mastery(103, 7, 100),)
    await service.masteries(link)
    source.masteries.assert_awaited_once_with("p", "br1")
    service.invalidate(1, 2)
    source.masteries.side_effect = GameUnavailable()
    with pytest.raises(GameUnavailable):
        await service.masteries(link)
    with pytest.raises(GameUnavailable):
        await service.masteries(link)
    assert source.masteries.await_count == 3
