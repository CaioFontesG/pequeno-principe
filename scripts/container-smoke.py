"""Smoke test inside the image, without connecting to Discord."""

import asyncio
from pathlib import Path

from pequeno_principe.config import Settings
from pequeno_principe.container import Container


async def main():
    container = Container(Settings.from_env(load_file=False))
    bot = container.create_bot()
    try:
        await bot.setup_hook()
        assert bot.tree.get_commands()
        print(f"Database migrated; {len(bot.tree.get_commands())} commands loaded", flush=True)
        tracks = await container.music_resolver.search("Beethoven moonlight sonata", 1)
        assert tracks, "No search results"
        print(f"Search found: {tracks[0].title}", flush=True)
        path = Path(await container.music_loader.load(tracks[0]))
        size = (await asyncio.to_thread(path.stat)).st_size
        assert size > 0
        print(f"Downloaded {size} bytes", flush=True)
    finally:
        await bot.close()


asyncio.run(main())
