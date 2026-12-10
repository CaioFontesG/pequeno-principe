import asyncio
import logging
import signal
import sys

import discord

from pequeno_principe.config import ConfigError, Settings
from pequeno_principe.container import Container


async def run(settings: Settings) -> int:
    container = Container(settings)
    bot = container.create_bot()
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(bot.start(settings.discord_token))
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        if not stopping:
            stopping = True
            loop.call_soon_threadsafe(task.cancel)

    previous = {}
    for sig in (signal.SIGINT, signal.SIGTERM):
        previous[sig] = signal.signal(sig, stop)
    try:
        await task
    except asyncio.CancelledError:
        if not stopping:
            raise
    except discord.LoginFailure:
        print("Token do Discord inválido. Confira DISCORD_TOKEN.", file=sys.stderr)
        return 1
    except discord.PrivilegedIntentsRequired:
        print("Ative os intents privilegiados do bot no portal do Discord.", file=sys.stderr)
        return 1
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        await bot.close()
    return 0


def main() -> int:
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"Configuração inválida: {exc}", file=sys.stderr)
        return 1
    logging.basicConfig(level=settings.log_level)
    logging.getLogger("pequeno_principe").setLevel(settings.log_level)

    return asyncio.run(run(settings))


if __name__ == "__main__":
    sys.exit(main())
