import asyncio
import codecs
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from pequeno_principe.config import ConfigError, Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.guild_settings import ChannelKind, GuildSettings
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.guild_settings import SQLiteGuildSettingsRepository
from pequeno_principe.services.guild_settings import GuildSettingsService
from pequeno_principe.services.sync import CommandSyncService


class FakeClock:
    def now(self):
        return datetime(2026, 1, 1, tzinfo=UTC)


class FakeRandom:
    def choice(self, values):
        return values[0]


class FakeSettingsRepository:
    def __init__(self):
        self.data = {}

    async def get(self, guild_id):
        return self.data.get(guild_id, GuildSettings(guild_id))

    async def set_channel(self, guild_id, kind, channel_id):
        from dataclasses import replace

        self.data[guild_id] = replace(
            await self.get(guild_id), **{f"{kind}_channel_id": channel_id}
        )


def test_config(monkeypatch):
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    with pytest.raises(ConfigError, match="DISCORD_TOKEN"):
        Settings.from_env(load_file=False)
    monkeypatch.setenv("DISCORD_TOKEN", "segredo")
    settings = Settings.from_env(load_file=False)
    assert "segredo" not in repr(settings)
    assert settings.database_path.is_absolute()
    monkeypatch.setenv("TIMEZONE", "invalid/zone")
    with pytest.raises(ConfigError, match="TIMEZONE"):
        Settings.from_env(load_file=False)


def test_polling_config(monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "token")
    for name in ("STEAM_POLL_SECONDS", "STEAM_POLL_STRATEGY", "XBOX_POLL_STRATEGY"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings.from_env(load_file=False)
    assert (settings.steam_poll_seconds, settings.steam_poll_strategy) == (300, "fixed")
    assert settings.xbox_poll_strategy == "adaptive"
    monkeypatch.setenv("STEAM_POLL_SECONDS", "60")
    monkeypatch.setenv("STEAM_POLL_STRATEGY", " FIXED ")
    monkeypatch.setenv("XBOX_POLL_STRATEGY", " ADAPTIVE ")
    assert Settings.from_env(load_file=False).steam_poll_seconds == 60
    for value in ("59", "inválido", "1.5"):
        monkeypatch.setenv("STEAM_POLL_SECONDS", value)
        with pytest.raises(
            ConfigError, match=r"STEAM_POLL_SECONDS deve ser um inteiro de pelo menos 60\."
        ):
            Settings.from_env(load_file=False)
    monkeypatch.setenv("STEAM_POLL_SECONDS", "300")
    for name in ("STEAM_POLL_STRATEGY", "XBOX_POLL_STRATEGY"):
        with monkeypatch.context() as env:
            env.setenv(name, "desconhecida")
            with pytest.raises(ConfigError, match=name):
                Settings.from_env(load_file=False)


async def test_service():
    service = GuildSettingsService(FakeSettingsRepository())
    await service.set_channel(1, ChannelKind.QUOTES, 42)
    assert (await service.get(1)).quotes_channel_id == 42
    assert (await service.get(2)).quotes_channel_id is None
    with pytest.raises(ValueError):
        await service.set_channel(1, "invalid", 42)


async def test_database(tmp_path):
    db = Database(tmp_path / "test.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteGuildSettingsRepository(db)
        await repo.set_channel(1, ChannelKind.QUOTES, 10)
        assert (await repo.get(1)).quotes_channel_id == 10
        assert (await repo.get(2)).quotes_channel_id is None
        with pytest.raises(RuntimeError):
            async with db.transaction() as conn:
                await conn.execute("UPDATE guild_settings SET quotes_channel_id = 99")
                raise RuntimeError()
        assert (await repo.get(1)).quotes_channel_id == 10

        async def increment():
            async with db.transaction() as conn:
                async with conn.execute(
                    "SELECT quotes_channel_id FROM guild_settings WHERE guild_id=1"
                ) as cursor:
                    value = (await cursor.fetchone())[0]
                await asyncio.sleep(0)
                await conn.execute(
                    "UPDATE guild_settings SET quotes_channel_id=? WHERE guild_id=1", (value + 1,)
                )

        await asyncio.gather(*(increment() for _ in range(20)))
        assert (await repo.get(1)).quotes_channel_id == 30
    finally:
        await db.close()


async def test_sync_decision():
    class Repository:
        data = {}

        async def get(self, guild_id):
            return self.data.get(guild_id)

        async def set(self, guild_id, value):
            self.data[guild_id] = value

        async def delete(self, guild_id):
            self.data.pop(guild_id, None)

    repo = Repository()
    service = CommandSyncService(repo)
    calls = []

    async def sync():
        calls.append(1)

    payload = [{"name": "ping"}]
    assert await service.sync(1, 10, payload, sync)
    assert not await service.sync(1, 10, payload, sync)
    assert await service.sync(1, 11, payload, sync)
    assert await service.sync(1, 11, [{"name": "pong"}], sync)
    assert await service.sync(1, 11, [{"name": "pong"}], sync, force=True)

    async def failure():
        raise RuntimeError()

    previous = repo.data[1]
    with pytest.raises(RuntimeError):
        await service.sync(1, 11, [{"name": "changed"}], failure)
    assert repo.data[1] == previous
    assert len(calls) == 4


async def test_features_are_registered_without_network(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "test")
    monkeypatch.delenv("RIOT_TFT_API_KEY", raising=False)
    monkeypatch.delenv("RIOT_API_KEY", raising=False)
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))
    bot = Container(Settings.from_env(load_file=False)).create_bot()
    try:
        await bot.setup_hook()
        assert bot.container.tft_source is None
        assert bot.container.game_poller is None
        from pequeno_principe.bot.features.general import help_pages

        help_text = "\n".join(page.description for page in help_pages(bot.tree.get_commands(), 0))
        for name in (
            "vincular riot",
            "desvincular riot",
            "tft perfil",
            "tft ranking",
            "vincular xbox",
            "desvincular xbox",
            "xbox perfil",
            "xbox ranking",
            "xbox online",
        ):
            assert f"/{name}" in help_text
        assert {command.name for command in bot.tree.get_commands()} == {
            "vincular",
            "desvincular",
            "tft",
            "lol",
            "xbox",
            "steam",
            "ping",
            "ajuda",
            "configurar",
            "guia",
            "aniversario",
            "jogo",
            "evento",
            "lembrar",
            "lembretes",
            "lembrete",
            "tocar",
            "pular",
            "voltar",
            "pausar",
            "continuar",
            "parar",
            "fila",
            "tocando",
            "volume",
            "loop",
            "radio",
            "embaralhar",
            "remover",
            "mover",
            "limpar",
            "avancar",
            "cache",
            "quote",
            "quoteremover",
            "sortear",
            "votar",
            "8ball",
            "dado",
            "moeda",
            "autoresposta",
            "admin",
            "quemdisse",
            "daily",
            "stats",
            "wrapped",
            "saldo",
            "extrato",
            "perfil",
            "ranking",
            "pix",
            "aposta",
            "loja",
            "comprar",
            "trivia",
            "velha",
            "duelo",
            "forca",
            "termo",
            "chutar",
            "desistir",
        }
        group = bot.tree.get_command("autoresposta")
        assert {command.name for command in bot.tree.get_command("stats").commands} == {
            "usuario",
            "servidor",
        }
        assert {command.name for command in bot.tree.get_command("jogo").commands} == {
            "seguir",
            "promocoes",
            "deixar",
            "bora",
            "lista",
        }
        assert {command.name for command in bot.tree.get_command("evento").commands} == {
            "criar",
            "lista",
            "cancelar",
        }
        assert {command.name for command in bot.tree.get_command("lembrete").commands} == {
            "cancelar"
        }
        assert {command.name for command in bot.tree.get_command("aniversario").commands} == {
            "definir",
            "remover",
            "lista",
            "proximos",
        }
        assert {command.name for command in bot.tree.get_command("trivia").commands} == {
            "jogar",
            "adicionar",
            "remover",
        }
        assert {command.name for command in bot.tree.get_command("comprar").commands} == {
            "apelido",
            "cor",
            "titulo",
        }
        assert {command.name for command in bot.tree.get_command("aposta").commands} == {
            "criar",
            "lista",
        }
        assert {command.name for command in group.commands} == {"listar"}
        admin = bot.tree.get_command("admin")
        assert {command.name for command in admin.get_command("autoresposta").commands} == {
            "adicionar",
            "remover",
        }
        config = bot.tree.get_command("configurar")
        assert config.default_permissions.manage_guild
        assert config.guild_only
        assert len(bot.tree.get_commands()) <= 100

        def check_options(options):
            assert len(options) <= 25
            optional_seen = False
            for option in options:
                assert 1 <= len(option["name"]) <= 32
                assert re.fullmatch(r"[\w-]+", option["name"]) is not None
                assert 1 <= len(option["description"]) <= 100
                assert len(option.get("choices", [])) <= 25
                if option["type"] not in (1, 2):
                    if not option.get("required", False):
                        optional_seen = True
                    else:
                        assert not optional_seen
                check_options(option.get("options", []))

        for command in bot.tree.get_commands():
            data = command.to_dict(bot.tree)
            assert 1 <= len(data["name"]) <= 32
            assert re.fullmatch(r"[\w-]+", data["name"]) is not None
            assert 1 <= len(data["description"]) <= 100
            assert len(data.get("options", [])) <= 25
            check_options(data.get("options", []))
            for option in data.get("options", []):
                assert 1 <= len(option["name"]) <= 32
                assert 1 <= len(option["description"]) <= 100
                assert len(option.get("choices", [])) <= 25
            if command.name not in {"ping", "ajuda"}:
                assert command.guild_only
        readme = await asyncio.to_thread(Path("README.md").read_text, encoding="utf-8")
        documented = set(re.findall(r"`(/[^`]+)`", readme))
        for command in bot.tree.walk_commands():
            if not hasattr(command, "commands"):
                signature = "/" + command.qualified_name
                for parameter in command.parameters:
                    signature += " " + (
                        parameter.name if parameter.required else f"[{parameter.name}]"
                    )
                assert signature in documented
        assert bot.tree.get_command("cache").default_permissions.manage_guild
        assert any(view.__class__.__name__ == "PanelView" for view in bot.persistent_views)
        dynamic = bot._connection._view_store._dynamic_items
        assert {item.__name__ for item in dynamic.values()} >= {"BetButton", "EventButton"}
    finally:
        await bot.close()


def test_versionable_text_is_utf8_without_corruption():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    names = result.stdout.decode("utf-8").split("\0")
    paths = [root / name for name in names if name]
    for path in paths:
        if not path.exists():  # Git also lists tracked files deleted from the working tree.
            continue
        data = path.read_bytes()
        assert not data.startswith(codecs.BOM_UTF8), path
        text = data.decode("utf-8")
        prose = re.sub(r"https?://[^\s`<>]+", "", text)
        assert not re.search(r"[A-Za-zÀ-ÿ]\?+[A-Za-zÀ-ÿ]", prose), path
