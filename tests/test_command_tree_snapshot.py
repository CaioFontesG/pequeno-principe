import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from pequeno_principe.bot.features.guide import Guide
from pequeno_principe.config import Settings
from pequeno_principe.container import Container

FIXTURES = Path(__file__).parent / "fixtures"


def normalize_commands(commands):
    """Sort only commands and subcommands; keep parameter and choice order intact."""

    def normalize(command):
        command = dict(command)
        if "options" in command:
            options = [normalize(option) for option in command["options"]]
            if all(option.get("type") in (1, 2) for option in options):
                options.sort(key=lambda option: (option.get("type"), option["name"]))
            command["options"] = options
        return command

    return sorted(
        (normalize(command) for command in commands), key=lambda c: (c["type"], c["name"])
    )


def assert_snapshot(name, actual):
    path = FIXTURES / name
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(actual, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    expected = json.loads(path.read_text(encoding="utf-8"))
    if name == "command_tree.json":
        actual, expected = normalize_commands(actual), normalize_commands(expected)
    assert actual == expected


async def test_command_tree_and_guide_snapshot(tmp_path, monkeypatch):
    settings = Settings(
        discord_token="fake-discord-token",
        database_path=tmp_path / "bot.db",
        timezone=ZoneInfo("America/Fortaleza"),
        log_level=logging.INFO,
        ytdlp_cookies=None,
        music_cache_dir=tmp_path / "music_cache",
        riot_api_key="fake-tft-key",
        riot_lol_api_key="fake-lol-key",
        openxbl_api_key="fake-xbox-key",
        steam_api_key="fake-steam-key",
    )
    container = Container(settings)
    container.clock = SimpleNamespace(now=lambda: datetime(2025, 1, 1, 12, tzinfo=UTC))
    bot = container.create_bot()
    try:
        await bot.setup_hook()
        assert_snapshot("command_tree.json", [c.to_dict(bot.tree) for c in bot.tree.get_commands()])

        monkeypatch.setattr(bot.tree, "fetch_commands", AsyncMock(return_value=[]))
        interaction = SimpleNamespace(
            guild=SimpleNamespace(id=1),
            response=SimpleNamespace(defer=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        await Guide.preview.callback(bot.get_cog("Guide"), interaction)
        embeds = [
            embed.to_dict()
            for call in interaction.followup.send.await_args_list
            for embed in call.kwargs["embeds"]
        ]
        assert embeds
        assert_snapshot("guide_snapshot.json", embeds)
    finally:
        await bot.close()
