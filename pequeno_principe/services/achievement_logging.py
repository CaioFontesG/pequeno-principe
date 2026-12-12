import time
from collections import OrderedDict

from pequeno_principe.ports.game_stats import GameSourceError


class AchievementWarnings:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.seen = OrderedDict()

    def log(self, logger, level, platform, stage, exc):
        detail = str(exc) if isinstance(exc, GameSourceError) else ""
        key = (stage, type(exc), detail)
        now = self.clock()
        if key in self.seen and now - self.seen[key] < 21600:
            return
        self.seen.pop(key, None)
        self.seen[key] = now
        if len(self.seen) > 128:
            self.seen.popitem(last=False)
        logger.log(
            level,
            "%s: %s: %s%s",
            platform,
            stage,
            type(exc).__name__,
            f": {detail}" if detail else "",
        )
