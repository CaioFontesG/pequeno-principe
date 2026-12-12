import json
import logging
import os
import pkgutil
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from pequeno_principe.bot import features
from pequeno_principe.bot.features.guide import Guide
from pequeno_principe.bot.guide_content import build_guide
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


@pytest.mark.parametrize(
    "enabled", [(), ("tft",), ("steam", "lol"), ("tft", "steam", "lol", "xbox")]
)
async def test_guide_independent_of_feature_order(tmp_path, monkeypatch, enabled):
    modules = list(pkgutil.iter_modules(features.__path__, features.__name__ + "."))
    game_names = {"duel_games", "lol", "steam", "tft", "trivia", "word_games", "xbox"}
    game_modules = [module for module in modules if module.name.rsplit(".", 1)[-1] in game_names]

    def with_game_order(ordered_games):
        games = iter(ordered_games)
        return [next(games) if module in game_modules else module for module in modules]

    guides = []
    orders = (game_modules, list(reversed(game_modules)), game_modules[::2] + game_modules[1::2])
    for index, order in enumerate(map(with_game_order, orders)):
        monkeypatch.setattr(
            "pequeno_principe.bot.client.pkgutil.iter_modules",
            lambda *args, order=order: iter(order),
        )
        settings = Settings(
            discord_token="fake-discord-token",
            database_path=tmp_path / f"bot{index}.db",
            music_cache_dir=tmp_path / f"cache{index}",
            timezone=ZoneInfo("America/Fortaleza"),
            log_level=logging.INFO,
            ytdlp_cookies=None,
            riot_api_key="fake" if "tft" in enabled else None,
            riot_lol_api_key="fake" if "lol" in enabled else None,
            openxbl_api_key="fake" if "xbox" in enabled else None,
            steam_api_key="fake" if "steam" in enabled else None,
        )
        bot = Container(settings).create_bot()
        try:
            await bot.setup_hook()
            guides.append(build_guide(bot.tree))
        finally:
            await bot.close()
    assert guides[0] == guides[1] == guides[2]
