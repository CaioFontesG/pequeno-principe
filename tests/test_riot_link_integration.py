from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from pequeno_principe.bot.features.riot import Riot
from pequeno_principe.bot.game_commands import parse_riot_id
from pequeno_principe.domain.game_events import SnapshotUpdate
from pequeno_principe.domain.game_stats import Queue, Rank, Tier
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.infra.riot import TftRiotSource
from pequeno_principe.infra.riot_lol import RiotApiLolProvider
from pequeno_principe.ports.game_stats import GameNotFound, GameUnavailable
from pequeno_principe.services.game_stats import GameLinkService
from pequeno_principe.services.riot_link import LinkStatus, RiotGameStrategy, RiotLinkService

MIGRATIONS = Path(__file__).resolve().parents[1] / "pequeno_principe/infra/migrations"


@pytest.fixture
async def repo(tmp_path):
    db = Database(tmp_path / "game.db")
    await db.open()
    staged = tmp_path / "staged"
    staged.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.name[:3] <= "022":
            (staged / path.name).write_bytes(path.read_bytes())
    await db.migrate(staged)
    repository = SQLiteGameStats(db)
    async with db.transaction() as connection:
        await connection.execute(
            "INSERT INTO game_links (guild_id,user_id,game,name,tag,puuid,platform) "
            "VALUES (1,2,'tft','Old','TAG','tft-p','br1')"
        )
    await db.migrate()
    yield repository
    await db.close()


class Response:
    status = 200
    headers = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self, **kwargs):
        return {"puuid": "lol-p"}


async def test_cog_to_sqlite_with_existing_tft(repo, monkeypatch):
    session = SimpleNamespace(get=Mock(return_value=Response()))
    provider = RiotApiLolProvider("fake-key", session=session)
    links = GameLinkService(provider, repo, "lol")
    cache = SimpleNamespace(invalidate=Mock())
    service = RiotLinkService(repo, [RiotGameStrategy("lol", links, cache.invalidate)])
    container = SimpleNamespace(riot_links=service)
    interaction = SimpleNamespace(
        guild_id=1, user=SimpleNamespace(id=2), response=SimpleNamespace(defer=AsyncMock())
    )
    respond = AsyncMock()
    monkeypatch.setattr("pequeno_principe.bot.features.riot.respond", respond)
    await Riot(container).link(interaction, "\u2066Nick\u2069#TAG", "br1")
    assert (await repo.get_link(1, 2, "lol")).puuid == "lol-p"
    assert (await repo.get_link(1, 2, "tft")).puuid == "tft-p"
    assert "/accounts/by-riot-id/Nick/TAG" in session.get.call_args.args[0]
    assert "americas.api.riotgames.com" in session.get.call_args.args[0]
    assert len(provider._limiter.requests) == 1
    respond.assert_awaited_once()


async def test_unexpected_http_status_is_logged_without_account_or_secret(
    repo, monkeypatch, caplog
):
    response = Response()
    response.status = 418
    session = SimpleNamespace(get=Mock(return_value=response))
    provider = RiotApiLolProvider("secret-key", session=session)
    links = GameLinkService(provider, repo, "lol")
    container = SimpleNamespace(riot_links=RiotLinkService(repo, [RiotGameStrategy("lol", links)]))
    interaction = SimpleNamespace(
        guild_id=1, user=SimpleNamespace(id=2), response=SimpleNamespace(defer=AsyncMock())
    )
    monkeypatch.setattr("pequeno_principe.bot.features.riot.respond", AsyncMock())
    await Riot(container).link(interaction, "PrivateName#TAG", "br1")
    assert "jogo=lol" in caplog.text and "GameUnavailable" in caplog.text and "418" in caplog.text
    assert all(value not in caplog.text for value in ("PrivateName", "secret-key", "https://"))


async def test_orchestration_preserves_and_replaces(repo):
    await repo.delete_link(1, 2, "tft")
    tft_source = SimpleNamespace(account=AsyncMock(return_value="tft-p"))
    lol_source = SimpleNamespace(account=AsyncMock(return_value="lol-p"))
    tft = GameLinkService(tft_source, repo, "tft")
    lol = GameLinkService(lol_source, repo, "lol")
    hook = Mock()
    service = RiotLinkService(
        repo, [RiotGameStrategy("tft", tft), RiotGameStrategy("lol", lol, hook, True)]
    )
    results = await service.link(1, 2, "Nick", "TAG", zoeira=True)
    assert [r.status for r in results] == [LinkStatus.LINKED, LinkStatus.LINKED]
    assert not (await repo.get_link(1, 2, "tft")).zoeira
    link = await repo.get_link(1, 2, "lol")
    rank = Rank(Tier.GOLD, "II", 10)
    await repo.save_snapshot(
        link, {Queue.RANKED_SOLO_5x5: rank}, ["match"], SnapshotUpdate(loss_streak=3)
    )
    await repo.save_collector_snapshot(link, "collector", "snapshot")
    results = await service.link(1, 2, "Renamed", "TAG")
    assert all(r.status == LinkStatus.UPDATED for r in results)
    updated = await repo.get_link(1, 2, "lol")
    assert updated.zoeira and updated.loss_streak == 3
    assert await repo.is_baselined(updated)
    assert await repo.get_rank(updated, Queue.RANKED_SOLO_5x5) == rank
    assert await repo.was_match_processed(updated, "match")
    assert await repo.get_collector_snapshot(updated, "collector") == "snapshot"
    await service.link(1, 2, "Renamed", "TAG", zoeira=False)
    assert not (await repo.get_link(1, 2, "lol")).zoeira
    tft_source.account.return_value = "new-tft"
    lol_source.account.side_effect = GameNotFound()
    results = await service.link(1, 2, "New", "TAG")
    assert [r.status for r in results] == [LinkStatus.LINKED, LinkStatus.NOT_FOUND]
    assert results[1].current.puuid == "lol-p"
    assert (await repo.get_link(1, 2, "tft")).puuid == "new-tft"
    lol_source.account.side_effect = GameUnavailable()
    results = await service.link(1, 2, "New", "TAG")
    assert results[1].status == LinkStatus.UNAVAILABLE
    assert results[1].current.puuid == "lol-p"
    lol_source.account.side_effect = None
    lol_source.account.return_value = "new-lol"
    await service.link(1, 2, "New", "TAG")
    replacement = await repo.get_link(1, 2, "lol")
    assert replacement.puuid == "new-lol" and replacement.loss_streak == 0
    assert not await repo.is_baselined(replacement)
    assert await repo.get_rank(replacement, Queue.RANKED_SOLO_5x5) is None
    assert not await repo.was_match_processed(replacement, "match")
    assert await repo.get_collector_snapshot(replacement, "collector") is None
    await repo.save_snapshot(link, {Queue.RANKED_SOLO_5x5: rank}, ["stale"])
    assert not await repo.was_match_processed(replacement, "stale")
    missing = RiotLinkService(repo, [RiotGameStrategy("tft", None), RiotGameStrategy("lol", None)])
    assert all(r.status == LinkStatus.NOT_CONFIGURED for r in await missing.link(1, 2, "A", "B"))
    assert await missing.unlink(1, 2) == {"tft": True, "lol": True}
    assert await repo.get_link(1, 2, "lol") is None
    assert hook.call_count == 4


def test_riot_id_removes_formatting():
    assert parse_riot_id("\u2066 Nick\u2069#\u200bTAG ") == ("Nick", "TAG")


@pytest.mark.parametrize("provider", [TftRiotSource, RiotApiLolProvider])
@pytest.mark.parametrize(
    ("platform", "host"),
    [("br1", "americas"), ("euw1", "europe"), ("kr", "asia"), ("oc1", "americas")],
)
async def test_account_region(provider, platform, host):
    source = provider("fake")
    source._request = AsyncMock(return_value={"puuid": "p"})
    assert await source.account("name", "tag", platform) == "p"
    assert source._request.await_args.args[0] == host


async def test_existing_production_state_survives_repeated_command(repo, monkeypatch):
    await repo.delete_link(1, 2, "tft")
    tft = GameLinkService(SimpleNamespace(account=AsyncMock(return_value="tft-p")), repo, "tft")
    lol = GameLinkService(SimpleNamespace(account=AsyncMock(return_value="lol-p")), repo, "lol")
    service = RiotLinkService(
        repo, [RiotGameStrategy("tft", tft), RiotGameStrategy("lol", lol, supports_zoeira=True)]
    )
    await service.link(1, 2, "Nick", "TAG", zoeira=True)
    rank = Rank(Tier.GOLD, "II", 10)
    for game in ("tft", "lol"):
        link = await repo.get_link(1, 2, game)
        await repo.save_snapshot(
            link, {Queue.RANKED_SOLO_5x5: rank}, ["match"], SnapshotUpdate(loss_streak=3)
        )
    interaction = SimpleNamespace(
        guild_id=1, user=SimpleNamespace(id=2), response=SimpleNamespace(defer=AsyncMock())
    )
    respond = AsyncMock()
    monkeypatch.setattr("pequeno_principe.bot.features.riot.respond", respond)
    for _ in range(2):
        await Riot(SimpleNamespace(riot_links=service)).link(interaction, "Nick#TAG")
        assert respond.await_args.args[1].count("Vínculo atualizado") == 2
        for game, puuid in (("tft", "tft-p"), ("lol", "lol-p")):
            link = await repo.get_link(1, 2, game)
            assert link.puuid == puuid and link.platform == "br1" and link.loss_streak == 3
            assert link.zoeira == (game == "lol")
            assert await repo.is_baselined(link)
            assert await repo.get_rank(link, Queue.RANKED_SOLO_5x5) == rank
            assert await repo.was_match_processed(link, "match")
