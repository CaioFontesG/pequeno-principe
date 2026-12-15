import time


class WarningLimiter:
    def __init__(self, logger, *, clock=time.monotonic, interval=3600):
        self.logger = logger
        self.clock = clock
        self.interval = interval
        self.last_warning = float("-inf")

    def warn(self, message):
        now = self.clock()
        if now - self.last_warning >= self.interval:
            self.logger.warning(message)
            self.last_warning = now
