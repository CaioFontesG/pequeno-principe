import inspect
import logging
from zoneinfo import ZoneInfo

import discord
from discord import app_commands

from pequeno_principe.config import Settings
from pequeno_principe.container import Container


async def test_runtime_permissions_are_hidden_by_root_defaults(tmp_path):
    settings = Settings(
        discord_token="fake-discord-token",
        database_path=tmp_path / "bot.db",
        music_cache_dir=tmp_path / "music_cache",
        timezone=ZoneInfo("America/Fortaleza"),
        log_level=logging.INFO,
        ytdlp_cookies=None,
        riot_api_key="fake-tft-key",
        riot_lol_api_key="fake-lol-key",
        openxbl_api_key="fake-xbox-key",
        steam_api_key="fake-steam-key",
    )
    bot = Container(settings).create_bot()
    try:
        await bot.setup_hook()
        roots = bot.tree.get_commands()
        for name in ("guia", "configurar", "admin", "cache"):
            root = bot.tree.get_command(name)
            assert root is not None and root.default_permissions is not None
            assert root.default_permissions.value

        for root in roots:
            commands = [root]
            if isinstance(root, app_commands.Group):
                commands.extend(root.walk_commands())
            for command in commands:
                if isinstance(command, app_commands.Group):
                    continue
                for check in command.checks:
                    if check.__qualname__ != "has_permissions.<locals>.predicate":
                        continue
                    required = inspect.getclosurevars(check).nonlocals["perms"]
                    # Configuração já restringe o grupo a gerentes; jogos exige admin em runtime.
                    if command.qualified_name == "configurar jogos":
                        assert required == {"administrator": True}
                        assert root.default_permissions.manage_guild
                        continue
                    assert root.default_permissions is not None, command.qualified_name
                    required_permissions = discord.Permissions(**required)
                    assert root.default_permissions.is_superset(required_permissions), (
                        command.qualified_name
                    )
    finally:
        await bot.close()
