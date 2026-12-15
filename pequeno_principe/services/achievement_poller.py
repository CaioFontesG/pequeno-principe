import asyncio
import logging
import random
import time

from pequeno_principe.ports.game_stats import GameRateLimited
from pequeno_principe.services.achievement_logging import AchievementWarnings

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
        monotonic=time.monotonic,
        tick_seconds=60,
    ):
        self.cycle, self.digest, self.publish_game_pass = cycle, digest, publish_game_pass
        self.sleep, self.jitter = sleep, jitter
        self.monotonic = monotonic
        self.tick_seconds = tick_seconds
        self.warnings = AchievementWarnings(monotonic)
        self._digest_retry_at = 0

    async def run(self):
        while True:
            try:
                await self.cycle.run()
            except Exception as exc:
                self.warnings.log(logger, logging.WARNING, self.cycle.platform, "ciclo", exc)
            if self.digest is not None and self.monotonic() >= self._digest_retry_at:
                self._digest_retry_at = self.monotonic() + 600
                try:
                    await self.digest.run(self.publish_game_pass)
                except GameRateLimited as exc:
                    self._digest_retry_at = self.monotonic() + 3600
                    self.warnings.log(
                        logger, logging.WARNING, self.cycle.platform, "Game Pass", exc
                    )
                except Exception as exc:
                    self._digest_retry_at = self.monotonic() + 21600
                    self.warnings.log(
                        logger, logging.WARNING, self.cycle.platform, "Game Pass", exc
                    )
            try:
                await self.sleep(self.tick_seconds + self.jitter(0, 5))
            except Exception as exc:
                self.warnings.log(logger, logging.WARNING, self.cycle.platform, "ciclo", exc)
