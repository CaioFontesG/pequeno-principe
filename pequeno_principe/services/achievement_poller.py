import asyncio
import logging
import random

from pequeno_principe.ports.game_stats import GameRateLimited

logger = logging.getLogger(__name__)


class AchievementPoller:
    def __init__(
        self,
        cycle,
        digest=None,
        publish_game_pass=None,
        *,
        sleep=asyncio.sleep,
        jitter=random.uniform,
    ):
        self.cycle, self.digest, self.publish_game_pass = cycle, digest, publish_game_pass
        self.sleep, self.jitter = sleep, jitter

    async def run(self):
        while True:
            try:
                await self.cycle.run()
            except Exception as exc:
                logger.warning("%s", type(exc).__name__)
            if self.digest is not None:
                try:
                    await self.digest.run(self.publish_game_pass)
                except GameRateLimited as exc:
                    logger.info("%s", type(exc).__name__)
                except Exception as exc:
                    logger.warning("%s", type(exc).__name__)
            try:
                await self.sleep(600 + self.jitter(0, 60))
            except Exception as exc:
                logger.warning("%s", type(exc).__name__)
