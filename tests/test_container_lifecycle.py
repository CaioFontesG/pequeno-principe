from types import SimpleNamespace

import pytest
from discord.ext import commands

from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.services.achievement_poller import AchievementPoller
from pequeno_principe.services.auto_betting_poller import AutoBetPoller
from pequeno_principe.services.clash import ClashPoller
from pequeno_principe.services.game_poller import GamePoller
from pequeno_principe.services.scheduler import Scheduler
from pequeno_principe.services.weekly_summary import WeeklySummary


@pytest.mark.parametrize(
    "enabled", [(), ("tft",), ("lol",), ("xbox",), ("steam",), ("tft", "lol", "xbox", "steam")]
)
def test_container_wiring(tmp_path, enabled):
    settings = Settings(
        "token",
        tmp_path / "db",
        "UTC",
        "INFO",
        None,
        riot_api_key="key" if "tft" in enabled else None,
        riot_lol_api_key="key" if "lol" in enabled else None,
        openxbl_api_key="key" if "xbox" in enabled else None,
        steam_api_key="key" if "steam" in enabled else None,
    )
    container = Container(settings)
    container.create_bot()
    expected = []
    if enabled:
        expected.append(WeeklySummary)
    if "lol" in enabled:
        expected.append(ClashPoller)
    expected.extend(AutoBetPoller for game in ("lol", "tft") if game in enabled)
    if "xbox" in enabled or "steam" in enabled:
        expected.append(Scheduler)
    expected.extend(GamePoller for game in ("tft", "lol") if game in enabled)
    expected.extend(AchievementPoller for game in ("xbox", "steam") if game in enabled)
    assert [type(poller) for poller in container.pollers] == expected
    assert (
        tuple(
            p
            for p in (
                container.game_poller,
                container.lol_poller,
                container.xbox_poller,
                container.steam_poller,
            )
            if p is not None
        )
        == tuple(
            container.pollers[-sum(game in enabled for game in ("tft", "lol", "xbox", "steam")) :]
        )
        if enabled
        else container.pollers == ()
    )
    specs = []
    if enabled:
        specs.append(("achievements", "conquistas", "🏆・conquistas"))
    for game, spec in (
        ("tft", ("tft", "tft", "♟️・tft")),
        ("lol", ("lol", "lol", "⚔️・lol")),
        ("xbox", ("xbox", "xbox", "🎮・xbox")),
    ):
        if game in enabled:
            specs.append(spec)
    if "xbox" in enabled or "steam" in enabled:
        specs.append(("deals", "promocoes", "🏷️・promocoes"))
    assert container.game_channel_specs == tuple(specs)
    for game, values in (
        (
            "tft",
            (
                container.tft_source,
                container.tft_links,
                container.tft_profile,
                container.game_poller,
            ),
        ),
        (
            "lol",
            (
                container.lol_source,
                container.lol_links,
                container.lol_profile,
                container.lol_queries,
                container.lol_poller,
            ),
        ),
        (
            "xbox",
            (
                container.xbox_source,
                container.xbox_repository,
                container.xbox_collector,
                container.xbox_links,
                container.xbox_queries,
                container.xbox_poller,
            ),
        ),
        (
            "steam",
            (
                container.steam_source,
                container.steam_provider,
                container.steam_repository,
                container.steam_collector,
                container.steam_links,
                container.steam_queries,
                container.steam_poller,
            ),
        ),
    ):
        assert all((value is not None) == (game in enabled) for value in values)
    assert (container.deals is not None) == bool({"xbox", "steam"} & set(enabled))


class FakeTask:
    def __init__(self, name, calls):
        self.name, self.calls = name, calls

    def cancel(self):
        self.calls.append(f"cancel {self.name}")

    def __await__(self):
        async def wait():
            self.calls.append(f"await {self.name}")

        return wait().__await__()


@pytest.mark.parametrize("close_fails", [False, True])
async def test_bot_lifecycle_order(monkeypatch, tmp_path, close_fails):
    calls = []

    def action(name):
        async def run(*args):
            calls.append(name)

        return run

    container = Container(Settings("token", tmp_path / "db", "UTC", "INFO", None))
    bot = container.create_bot()
    container.database.open = action("open")
    container.database.migrate = action("migrate")
    container.database.close = action("database close")
    container.duel_games.escrows.recover = action("recover")
    container.music_cache.reconcile = action("reconcile")
    container.music_cache.run_cleanup = action("cleanup coroutine")
    container.xbox_source = SimpleNamespace(close=action("xbox close"))
    container.pollers = (object(), object())
    monkeypatch.setattr(
        "pequeno_principe.bot.client.pkgutil.iter_modules",
        lambda *args: [SimpleNamespace(name="feature")],
    )

    def create_task(coro):
        name = (
            "cleanup"
            if not calls or calls[-1] == "reconcile"
            else f"poller {len([c for c in calls if c.startswith('create poller')]) + 1}"
        )
        calls.append(f"create {name}")
        coro.close()
        return FakeTask(name, calls)

    monkeypatch.setattr("pequeno_principe.bot.client.asyncio.create_task", create_task)
    monkeypatch.setattr(
        "pequeno_principe.bot.client.importlib.import_module",
        lambda name: SimpleNamespace(setup=action("feature")),
    )

    async def super_close(self):
        calls.append("super close")
        if close_fails:
            raise RuntimeError("close failed")

    monkeypatch.setattr(commands.Bot, "close", super_close)
    await bot.setup_hook()
    assert calls == [
        "open",
        "migrate",
        "recover",
        "reconcile",
        "create cleanup",
        "feature",
        "create poller 1",
        "create poller 2",
    ]
    if close_fails:
        with pytest.raises(RuntimeError, match="close failed"):
            await bot.close()
    else:
        await bot.close()
    assert calls[8:] == [
        "cancel poller 1",
        "cancel poller 2",
        "await poller 1",
        "await poller 2",
        "cancel cleanup",
        "await cleanup",
        "super close",
        "xbox close",
        "database close",
    ]
