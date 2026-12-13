import asyncio
import logging

from pequeno_principe.domain.music_queue import LoopMode
from pequeno_principe.services.radio import RadioSession

log = logging.getLogger("pequeno_principe.services.music_player")


class RadioCoordinator:
    def __init__(
        self,
        recommender,
        preferences,
        max_duration,
        cache,
        lock,
        get_player,
        spawn,
        start,
        prefetch,
        timer,
        notify,
    ):
        self.recommender = recommender
        self.preferences = preferences
        self.max_duration = max_duration
        self.cache = cache
        self.lock = lock
        self.get_player = get_player
        self.spawn = spawn
        self.start = start
        self.prefetch = prefetch
        self.timer = timer
        self.notify = notify

    async def initialize(self, guild_id, p):
        if self.recommender and self.preferences:
            p.radio = RadioSession(self.recommender, self.max_duration)
            p.radio_enabled = await self.preferences.get_radio_enabled(guild_id)

    def started(self, guild_id, p, track, position):
        if p.radio and position == 0:
            p.radio.started(track)
            self.schedule(guild_id, p)

    def reject(self, p, track):
        if track and track.radio_seed_title and p.radio:
            p.radio.reject(track)

    def state(self, p):
        return (
            "procurando"
            if p.radio_task and not p.radio_task.done()
            else (p.radio.reason or "filtradas")
            if p.radio_enabled and p.radio and p.radio.exhausted
            else "sem referência"
            if p.radio_enabled and p.radio and not p.radio.seeds
            else "inativo"
        )

    async def get_enabled(self, guild_id):
        return await self.preferences.get_radio_enabled(guild_id) if self.preferences else False

    async def set_enabled(self, guild_id, enabled):
        if not self.preferences:
            raise RuntimeError("Rádio indisponível.")
        await self.preferences.set_radio_enabled(guild_id, enabled)
        async with self.lock(guild_id):
            p = self.get_player(guild_id)
            if not p:
                return
            p.radio_enabled = enabled
            if enabled and p.radio:
                p.radio.exhausted = False
                p.radio.cache.clear()
                self.schedule(guild_id, p)
            else:
                await self.discard(p)
            self.timer(guild_id, p)
            self.notify("state_changed", guild_id)

    async def discard(self, p):
        if p.radio_task:
            p.radio_task.cancel()
            p.radio_task = None
        for track in list(p.queue.upcoming):
            if track.radio_seed_title:
                p.queue.upcoming.remove(track)
                await self.cache.unpin(track)
        self.prefetch(p)

    def schedule(self, guild_id, p):
        if (
            not p.radio
            or not p.radio_enabled
            or p.radio.exhausted
            or p.listeners == 0
            or p.queue.loop != LoopMode.OFF
            or p.queue.upcoming
            or (p.radio_task and not p.radio_task.done())
        ):
            return
        p.radio_task = self.spawn(self.find(guild_id, p))

    async def find(self, guild_id, p):
        try:
            track = await p.radio.choose()
            async with self.lock(guild_id):
                if (
                    self.get_player(guild_id) is not p
                    or not p.radio_enabled
                    or p.queue.loop != LoopMode.OFF
                    or p.listeners == 0
                    or p.queue.upcoming
                ):
                    return
                if track:
                    await self.cache.pin(track)
                    p.queue.upcoming.append(track)
                    if p.queue.current is None:
                        p.queue.current = p.queue.upcoming.pop(0)
                        self.start(guild_id, p)
                    self.prefetch(p)
                self.notify("state_changed", guild_id)
        except Exception as exc:
            log.warning("Falha ao preparar rádio: %s", type(exc).__name__)
            async with self.lock(guild_id):
                if self.get_player(guild_id) is p:
                    p.radio.exhausted = True
                    p.radio.reason = "falha"
                    self.notify("state_changed", guild_id)
        finally:
            if p.radio_task is asyncio.current_task():
                p.radio_task = None
                if self.get_player(guild_id) is p:
                    self.timer(guild_id, p)
                self.notify("state_changed", guild_id)
