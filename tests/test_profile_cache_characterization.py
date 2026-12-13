from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.domain.game_stats import GameLink
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.services.game_profile import GameProfileService
from pequeno_principe.services.lol_profile import LolProfileService
from pequeno_principe.services.lol_queries import LolQueries


@pytest.mark.parametrize("service_type", [GameProfileService, LolProfileService, LolQueries])
async def test_cache_expiry_lru_and_failed_queries(service_type):
    now = [0.0]
    calls = []
    fail = [False]

    async def fetch(puuid, platform):
        calls.append(puuid)
        if fail[0]:
            raise RuntimeError("failure")
        return None if service_type is LolQueries else []

    repository = SimpleNamespace(get_rank=AsyncMock(return_value=None))
    source = SimpleNamespace(match_ids=fetch, live_game=fetch)
    cache = TtlCache(10, 2, lambda: now[0])
    service = (
        LolQueries(repository, source, source, cache)
        if service_type is LolQueries
        else service_type(repository, source, cache)
    )
    links = [GameLink(1, i, "lol", "name", "tag", str(i)) for i in range(3)]

    async def query(link):
        if service_type is LolQueries:
            return await service._query("live", link)
        return await service.profile(link)

    await query(links[0])
    await query(links[1])
    now[0] = 9.0
    await query(links[0])
    await query(links[2])
    await query(links[0])
    assert calls == ["0", "1", "2"]
    await query(links[1])
    assert calls == ["0", "1", "2", "1"]
    now[0] = 10.0
    await query(links[0])
    assert calls == ["0", "1", "2", "1", "0"]
    fail[0] = True
    now[0] = 20.0
    with pytest.raises(RuntimeError):
        await query(links[0])
    with pytest.raises(RuntimeError):
        await query(links[0])
    assert calls[-2:] == ["0", "0"]


@pytest.mark.parametrize("service_type", [LolProfileService, LolQueries])
async def test_invalidation_is_scoped_to_guild_and_user(service_type):
    calls = []

    async def fetch(puuid, platform):
        calls.append(puuid)
        return None if service_type is LolQueries else []

    repository = SimpleNamespace(get_rank=AsyncMock(return_value=None))
    source = SimpleNamespace(match_ids=fetch, live_game=fetch, masteries=fetch)
    cache = TtlCache(60, 128)
    service = (
        LolQueries(repository, source, source, cache)
        if service_type is LolQueries
        else service_type(repository, source, cache)
    )
    links = [
        GameLink(g, u, "lol", "name", "tag", str(p))
        for g, u, p in [(1, 2, 1), (1, 2, 2), (1, 3, 3), (2, 2, 4)]
    ]

    async def query(link):
        if service_type is LolQueries:
            await service._query("live", link)
            await service.masteries(link)
        else:
            await service.profile(link)

    for link in links:
        await query(link)
    service.invalidate(1, 2)
    for link in links:
        await query(link)
    expected = ["1", "2", "3", "4", "1", "2"]
    assert calls == (
        [x for x in expected for _ in range(2)] if service_type is LolQueries else expected
    )
