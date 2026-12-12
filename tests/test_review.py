import asyncio
import signal
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest
from discord import app_commands

import main
from pequeno_principe.bot.channels import resolve_posting_channel
from pequeno_principe.bot.features.general import help_pages
from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.guild_settings import ChannelKind
from pequeno_principe.infra.database import Database


def test_import_main_without_token(monkeypatch):
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    result = subprocess.run(
        [sys.executable, "-c", "import main"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


async def test_lote2_migrations_are_idempotent(tmp_path):
    db = Database(tmp_path / "lote2.db")
    await db.open()
    try:
        await db.migrate()
        migrations = Path("pequeno_principe/infra/migrations")
        async with db.connection() as conn:
            for number in ("032", "033", "034"):
                path = await asyncio.to_thread(
                    lambda prefix=number: next(migrations.glob(f"{prefix}_*.sql"))
                )
                script = await asyncio.to_thread(path.read_text, encoding="utf-8")
                await conn.executescript(script)
                await conn.executescript(script)
    finally:
        await db.close()


async def test_upgrade_database_from_main(tmp_path):
    migrations = Path("pequeno_principe/infra/migrations")
    main_migrations = tmp_path / "main_migrations"
    main_migrations.mkdir()
    for path in await asyncio.to_thread(lambda: list(migrations.glob("*.sql"))):
        if path.name[:3] not in {"032", "033", "034"}:
            (main_migrations / path.name).write_bytes(path.read_bytes())
    db = Database(tmp_path / "main.db")
    await db.open()
    try:
        await db.migrate(main_migrations)
        await db.migrate()
        await db.migrate()
        async with db.connection() as conn:
            async with conn.execute("SELECT version FROM schema_migrations") as cursor:
                versions = {row[0] for row in await cursor.fetchall()}
            assert {"032", "033", "034", "035"} <= versions
            for table in (
                "auto_bets",
                "weekly_match_results",
                "clash_deliveries",
                "achievement_rewards",
            ):
                async with conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ) as cursor:
                    assert await cursor.fetchone()
    finally:
        await db.close()


async def test_migration_sql_and_duplicate(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_first.sql").write_text(
        "CREATE TABLE logs (value TEXT);\n"
        "CREATE TRIGGER example AFTER INSERT ON logs BEGIN "
        "UPDATE logs SET value = 'a;b' WHERE rowid = NEW.rowid; END;\n"
        "-- a comment;\nINSERT INTO logs VALUES ('one;two');",
        encoding="utf-8",
    )
    db = Database(tmp_path / "test.db")
    await db.open()
    try:
        await db.migrate(migrations)
        await db.migrate(migrations)
        async with (
            db.connection() as conn,
            conn.execute("SELECT value FROM logs") as cursor,
        ):
            assert await cursor.fetchone() == ("a;b",)
        (migrations / "001_duplicate.sql").write_text("SELECT 1;", encoding="utf-8")
        with pytest.raises(ValueError, match="duplicado"):
            await db.migrate(migrations)
    finally:
        await db.close()


def test_help_limits_groups_and_permissions():
    async def callback(interaction: discord.Interaction):
        pass

    group = app_commands.Group(name="publico", description="Grupo")
    nested = app_commands.Group(name="subgrupo", description="Subgrupo", parent=group)
    for index in range(25):
        nested.add_command(
            app_commands.Command(name=f"cmd{index}", description="x" * 100, callback=callback)
        )
    admin = app_commands.Group(
        name="admin",
        description="Admin",
        default_permissions=discord.Permissions(manage_guild=True),
    )
    admin.add_command(app_commands.Command(name="segredo", description="Admin", callback=callback))
    pages = help_pages([group] * 10 + [admin], 0)
    assert len(pages) > 1
    assert all(len(page) <= 6000 and len(page.description) <= 4096 for page in pages)
    text = "".join(page.description for page in pages)
    assert "/publico subgrupo cmd0" in text and "/admin" not in text
    assert "5 minutos" in text and "6 horas" in text and "Clash" in text
    assert "/admin segredo" in "".join(
        page.description
        for page in help_pages([admin], discord.Permissions(manage_guild=True).value)
    )


@pytest.mark.parametrize(
    "error", [discord.LoginFailure("bad"), discord.PrivilegedIntentsRequired(None)]
)
async def test_start_errors_close_once(error, monkeypatch, capsys):
    bot = SimpleNamespace(start=AsyncMock(side_effect=error), close=AsyncMock())
    monkeypatch.setattr(main, "Container", lambda settings: SimpleNamespace(create_bot=lambda: bot))
    assert await main.run(SimpleNamespace(discord_token="token")) == 1
    bot.close.assert_awaited_once()
    assert "Traceback" not in capsys.readouterr().err


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
async def test_signal_cancels_start_and_closes_once(monkeypatch, signum):
    started = asyncio.Event()

    async def start(token):
        started.set()
        await asyncio.Event().wait()

    bot = SimpleNamespace(start=start, close=AsyncMock())
    handlers = {}
    monkeypatch.setattr(main, "Container", lambda settings: SimpleNamespace(create_bot=lambda: bot))
    monkeypatch.setattr(
        main.signal, "signal", lambda sig, handler: handlers.setdefault(sig, handler)
    )
    task = asyncio.create_task(main.run(SimpleNamespace(discord_token="token")))
    await started.wait()
    handlers[signum](signum, None)
    assert await task == 0
    bot.close.assert_awaited_once()


def test_channel_kind_columns():
    assert ChannelKind.WELCOME.column == "welcome_channel_id"


async def test_channel_falls_back_when_send_is_denied():
    def channel(can_send):
        permissions = SimpleNamespace(view_channel=True, send_messages=can_send)
        return SimpleNamespace(permissions_for=lambda member: permissions)

    denied, fallback = channel(False), channel(True)
    guild = SimpleNamespace(
        id=1, me=object(), system_channel=fallback, get_channel=lambda _: denied
    )
    service = SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(quotes_channel_id=42)))
    assert await resolve_posting_channel(guild, service, ChannelKind.QUOTES) is fallback
    guild.system_channel = denied
    assert await resolve_posting_channel(guild, service, ChannelKind.QUOTES) is None


async def test_shutdown_waits_for_tasks_and_flushes_counters(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "test")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))
    container = Container(Settings.from_env(load_file=False))
    bot = container.create_bot()
    await bot.setup_hook()
    started = asyncio.Event()
    finished = []

    async def background():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            async with container.database.connection():
                finished.append(True)

    task = asyncio.create_task(background())
    bot.get_cog("Trivia").tasks.add(task)
    await started.wait()
    await container.economy.message(1, 2, datetime.now(UTC))
    await bot.close()
    assert task.done() and finished == [True]
    assert not container.economy.pending
    db = Database(tmp_path / "bot.db")
    await db.open()
    try:
        async with (
            db.connection() as conn,
            conn.execute("SELECT messages, xp FROM economy_days") as cursor,
        ):
            assert await cursor.fetchone() == (1, 10)
    finally:
        await db.close()


@pytest.mark.parametrize("tft,lol", [(False, False), (True, False), (False, True), (True, True)])
async def test_pollers_start_independently_and_stop(tmp_path, monkeypatch, tft, lol):
    monkeypatch.setenv("DISCORD_TOKEN", "test")
    monkeypatch.delenv("RIOT_API_KEY", raising=False)
    monkeypatch.delenv("OPENXBL_API_KEY", raising=False)
    monkeypatch.delenv("STEAM_API_KEY", raising=False)
    for name, enabled in (("RIOT_TFT_API_KEY", tft), ("RIOT_LOL_API_KEY", lol)):
        if enabled:
            monkeypatch.setenv(name, "test-key")
        else:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))
    container = Container(Settings.from_env(load_file=False))
    bot = container.create_bot()
    assert len(container.pollers) == bool(tft or lol) + 2 * (tft + lol) + lol
    assert bool(container.lol_poller) == lol
    assert bool(container.game_poller) == tft
    assert (
        ("lol", "lol", "⚔️・lol") in container.game_channel_specs
        if lol
        else all(spec[0] != "lol" for spec in container.game_channel_specs)
    )
    await bot.setup_hook()
    tasks = bot._poller_tasks.copy()
    assert len(tasks) == bool(tft or lol) + 2 * (tft + lol) + lol
    await bot.close()
    assert all(task.cancelled() for task in tasks)


async def test_game_poller_survives_sync_and_stops_on_close(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "test")
    monkeypatch.setenv("RIOT_TFT_API_KEY", "test-key")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))
    container = Container(Settings.from_env(load_file=False))
    bot = container.create_bot()
    await bot.setup_hook()
    task = bot._poller_tasks[0]
    container.command_sync.sync = AsyncMock()
    guild = discord.Object(id=1)
    await bot.sync_guild(guild)
    assert task is not None and not task.done()
    await bot.close()
    assert task.done()


def test_invite_permissions_cover_bot_operations():
    permissions = discord.Permissions(563225271192640)
    for permission in (
        "view_channel",
        "send_messages",
        "embed_links",
        "attach_files",
        "read_message_history",
        "add_reactions",
        "connect",
        "speak",
        "manage_roles",
        "manage_nicknames",
        "send_messages_in_threads",
    ):
        assert getattr(permissions, permission), permission
