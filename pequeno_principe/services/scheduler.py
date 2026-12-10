import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from pequeno_principe.ports.core import Clock

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(
        self,
        clock: Clock,
        next_due: Callable[[], Awaitable[datetime | None]],
        run_due: Callable[[], Awaitable[None]],
        retry_seconds: float = 60,
    ):
        self.clock = clock
        self.next_due = next_due
        self.run_due = run_due
        self.retry_seconds = retry_seconds
        self._wake = asyncio.Event()

    def wake(self) -> None:
        self._wake.set()

    async def run(self) -> None:
        while True:
            self._wake.clear()
            try:
                due = await self.next_due()
                if due is not None and due <= self.clock.now():
                    await self.run_due()
                    continue
                delay = max(0, (due - self.clock.now()).total_seconds()) if due else None
            except Exception:
                logger.exception("Erro no agendador; tentando novamente")
                delay = self.retry_seconds
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
