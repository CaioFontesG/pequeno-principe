"""Verificação offline da imagem, sem token e sem conexão ao Discord."""

import asyncio
import ctypes.util
import os
import shutil
from pathlib import Path
from zoneinfo import ZoneInfo

from pequeno_principe.config import Settings
from pequeno_principe.container import Container


async def main():
    assert not os.environ.get("DISCORD_TOKEN")
    assert os.getuid() != 0
    assert shutil.which("ffmpeg") and shutil.which("deno")
    assert ctypes.util.find_library("opus")
    settings = Settings("", Path("/data/smoke.db"), ZoneInfo("UTC"), 20, None, Path("/data/cache"))
    container = Container(settings)
    bot = container.create_bot()
    try:
        await bot.setup_hook()
        assert bot.tree.get_commands()
        async with (
            container.database.connection() as db,
            db.execute("SELECT COUNT(*) FROM schema_migrations") as cursor,
        ):
            assert (await cursor.fetchone())[0] > 0
        print(f"Migrações e {len(bot.tree.get_commands())} comandos carregados; dependências OK.")
    finally:
        await bot.close()


asyncio.run(main())
