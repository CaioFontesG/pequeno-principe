import asyncio
import contextlib
import logging
from dataclasses import dataclass, field
from weakref import WeakValueDictionary

from pequeno_principe.domain.music_queue import LoopMode, MusicQueue, Progress, Track
from pequeno_principe.ports.core import Clock, RandomProvider
from pequeno_principe.ports.music import AudioOutput, MusicCacheManager, PlayerListener, TrackLoader
from pequeno_principe.services.radio import RadioSession

log = logging.getLogger(__name__)


class ConsecutivePlaybackFailures(Exception):
    """Playback stopped after repeated failures."""


@dataclass(frozen=True, slots=True)
class PlayerSnapshot:
    current: Track | None
    position: float
    duration: float | None
    queue: tuple[Track, ...]
    loop: LoopMode
    volume: int
    paused: bool
    loading: bool
    radio_enabled: bool = False
    radio_state: str = "inativo"


@dataclass(slots=True)
class _Player:
    output: AudioOutput
    bitrate: int
    queue: MusicQueue = field(default_factory=MusicQueue)
    progress: Progress = field(default_factory=Progress)
    volume: int = 100
    paused: bool = False
    loading: bool = False
    generation: int = 0
    load: asyncio.Task | None = None
    prefetch: list[asyncio.Task] = field(default_factory=list)
    idle: asyncio.Task | None = None
    idle_kind: str | None = None
    listeners: int | None = None
    failures: int = 0
    radio_enabled: bool = False
    radio: RadioSession | None = None
    radio_task: asyncio.Task | None = None


class MusicPlayerService:
    def __init__(
        self,
        loader: TrackLoader,
        cache: MusicCacheManager,
        clock: Clock,
        random: RandomProvider,
        listener: PlayerListener,
        *,
        idle_seconds: float = 180,
        max_pause_seconds: float = 1800,
        recommender=None,
        radio_preferences=None,
        max_radio_duration: float = 1800,
    ):
        self.loader, self.cache, self.clock = loader, cache, clock
        self.random, self.listener, self.idle_seconds = random, listener, idle_seconds
        self.recommender, self.radio_preferences = recommender, radio_preferences
        self.max_radio_duration = max_radio_duration
        self.max_pause_seconds = max_pause_seconds
        self._players: dict[int, _Player] = {}
        self._locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()
        self._tasks: set[asyncio.Task] = set()
        self._closed = False

    def _lock(self, guild_id):
        return self._locks.setdefault(guild_id, asyncio.Lock())

    def _now(self):
        return self.clock.now().timestamp()

    def _spawn(self, coroutine):
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _event(self, name, *args):
        try:
            await getattr(self.listener, name)(*args)
        except Exception:
            log.exception("Falha ao entregar evento do player")

    def _notify(self, name, *args):
        self._spawn(self._event(name, *args))

    def _idle_kind(self, p):
        if p.listeners == 0:
            return "sem ouvintes"
        if p.paused:
            return "pausa prolongada"
        if (
            p.queue.current is None
            and not p.loading
            and (not p.radio_enabled or not p.radio_task or p.radio_task.done())
        ):
            return "fila encerrada"
        return None

    def _timer(self, guild_id, p):
        kind = self._idle_kind(p)
        if kind == p.idle_kind and p.idle and not p.idle.done():
            return
        if p.idle:
            p.idle.cancel()
            p.idle = None
        p.idle_kind = kind
        if kind:
            p.idle = self._spawn(self._idle(guild_id, p, kind))

    async def _idle(self, guild_id, p, kind):
        try:
            seconds = self.max_pause_seconds if kind == "pausa prolongada" else self.idle_seconds
            await asyncio.sleep(seconds)
            async with self._lock(guild_id):
                if self._players.get(guild_id) is p and self._idle_kind(p) == kind:
                    p.idle = None
                    if getattr(self.listener, "idle_expired", None):
                        await self._event("idle_expired", guild_id, kind)
                    await self._remove_player(guild_id, p, kind)
        except asyncio.CancelledError:
            pass

    def _prefetch(self, p):
        for task in p.prefetch:
            task.cancel()
        p.prefetch = [self._spawn(self._prefetch_one(track)) for track in p.queue.upcoming[:2]]

    async def _prefetch_one(self, track):
        try:
            await self.loader.load(track)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.debug("Pré-download não concluído", exc_info=True)

    def _invalidate(self, p):
        p.generation += 1
        if p.load:
            p.load.cancel()
            p.load = None
        p.loading = False

    def _start(self, guild_id, p, position=0):
        self._invalidate(p)
        p.progress = Progress(position, None, p.queue.current.duration)
        p.loading = True
        generation = p.generation
        p.load = self._spawn(self._load(guild_id, p, generation, p.queue.current, position))
        self._timer(guild_id, p)

    async def _load(self, guild_id, p, generation, track, position):
        try:
            source = await self.loader.load(track)
            async with self._lock(guild_id):
                if self._players.get(guild_id) is not p or generation != p.generation:
                    return
                loop = asyncio.get_running_loop()

                def after(error):
                    with contextlib.suppress(RuntimeError):
                        loop.call_soon_threadsafe(
                            self._after_thread, guild_id, p, generation, error
                        )

                await self.cache.touch(track)
                log.info(
                    "Iniciando faixa: guild=%s título=%r posição=%.1f volume=%s",
                    guild_id,
                    track.title,
                    position,
                    p.volume,
                )
                current_bitrate = getattr(p.output, "bitrate", lambda: None)()
                await p.output.play(
                    source,
                    seek=position,
                    volume=p.volume,
                    bitrate=current_bitrate or p.bitrate,
                    after=after,
                )
                if p.paused:
                    await p.output.pause()
                else:
                    p.progress.resume(self._now())
                p.loading = False
                p.load = None
                if p.radio and position == 0:
                    p.radio.started(track)
                    self._schedule_radio(guild_id, p)
                self._notify("track_started", guild_id, track)
                self._notify("state_changed", guild_id)
                self._timer(guild_id, p)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            async with self._lock(guild_id):
                if self._players.get(guild_id) is p and generation == p.generation:
                    p.load = None
                    self._notify(
                        "error",
                        guild_id,
                        track,
                        ConsecutivePlaybackFailures(str(error)) if p.failures >= 2 else error,
                    )
                    await self._advance(guild_id, p, failed=True)

    def _after_thread(self, guild_id, p, generation, error):
        self._spawn(self._after(guild_id, p, generation, error))

    async def _after(self, guild_id, p, generation, error):
        async with self._lock(guild_id):
            if self._players.get(guild_id) is not p or generation != p.generation:
                return
            log.info(
                "Fim da faixa: guild=%s título=%r posição=%.1f erro=%s",
                guild_id,
                p.queue.current.title if p.queue.current else None,
                p.progress.at(self._now()),
                type(error).__name__ if error else "nenhum",
            )
            if error:
                self._notify(
                    "error",
                    guild_id,
                    p.queue.current,
                    ConsecutivePlaybackFailures(str(error)) if p.failures >= 2 else error,
                )
            await self._advance(guild_id, p, failed=error is not None)

    async def _advance(self, guild_id, p, *, skipped=False, failed=False):
        self._invalidate(p)
        if failed and p.failures >= 2:
            log.warning("Três falhas consecutivas; verifique YTDLP_COOKIES e tente mais tarde.")
            await self._remove_player(guild_id, p)
            return
        if not failed:
            p.failures = 0
        old = p.queue.current
        if old and old.radio_seed_title and (skipped or failed) and p.radio:
            p.radio.reject(old)
        # Failed tracks must not re-enter a queue loop, or repeat a track loop.
        if failed or (skipped and old and old.radio_seed_title):
            if failed:
                p.failures += 1
            p.queue.loop, mode = LoopMode.OFF, p.queue.loop
            p.queue.advance(skipped=True)
            p.queue.loop = mode
        else:
            p.queue.advance(skipped=skipped)
        if p.listeners == 0 and p.queue.current and p.queue.current.radio_seed_title:
            p.queue.upcoming.insert(0, p.queue.current)
            p.queue.current = None
        retained = (
            not failed
            and not (skipped and old and old.radio_seed_title)
            and (p.queue.loop == LoopMode.QUEUE or (p.queue.loop == LoopMode.TRACK and not skipped))
        )
        if old is not None and not retained:
            await self.cache.unpin(old)
        p.paused = False
        if p.queue.current:
            self._start(guild_id, p)
        else:
            p.progress = Progress()
            if not p.radio_task or p.radio_task.done():
                self._schedule_radio(guild_id, p)
            if not p.radio_task or p.radio_task.done():
                self._notify("queue_finished", guild_id)
            self._timer(guild_id, p)
        self._prefetch(p)
        self._notify("state_changed", guild_id)

    async def enqueue(
        self,
        guild_id: int,
        tracks: Track | list[Track],
        output: AudioOutput | None = None,
        *,
        bitrate: int = 128000,
    ):
        tracks = [tracks] if isinstance(tracks, Track) else list(tracks)
        if not tracks:
            return
        async with self._lock(guild_id):
            if self._closed:
                raise RuntimeError("Serviço encerrado.")
            p = self._players.get(guild_id)
            if (
                len(tracks)
                + (
                    sum(not t.radio_seed_title for t in p.queue.upcoming)
                    + bool(p.queue.current and not p.queue.current.radio_seed_title)
                    if p
                    else 0
                )
                > 500
            ):
                raise ValueError("A fila comporta no máximo 500 faixas.")
            if p is None:
                if output is None:
                    raise ValueError("Saída de áudio necessária.")
                p = self._players[guild_id] = _Player(output, bitrate)
                if self.recommender and self.radio_preferences:
                    p.radio = RadioSession(self.recommender, self.max_radio_duration)
                    p.radio_enabled = await self.radio_preferences.get_radio_enabled(guild_id)
            if p.radio_task:
                p.radio_task.cancel()
                p.radio_task = None
            pinned = []
            try:
                for track in tracks:
                    await self.cache.pin(track)
                    pinned.append(track)
                    await self.cache.touch(track)
            except BaseException:
                for track in pinned:
                    await self.cache.unpin(track)
                if not p.queue.current and not p.queue.upcoming:
                    self._players.pop(guild_id, None)
                raise
            position = sum(not t.radio_seed_title for t in p.queue.upcoming) + (
                1 if p.queue.current else 0
            )
            index = next(
                (i for i, t in enumerate(p.queue.upcoming) if t.radio_seed_title),
                len(p.queue.upcoming),
            )
            p.queue.upcoming[index:index] = tracks
            if p.queue.current is None:
                p.queue.current = p.queue.upcoming.pop(0)
                self._start(guild_id, p)
            self._prefetch(p)
            self._notify("state_changed", guild_id)
            return position

    async def snapshot(self, guild_id):
        async with self._lock(guild_id):
            p = self._players.get(guild_id)
            if p is None:
                return None
            return PlayerSnapshot(
                p.queue.current,
                p.progress.at(self._now()),
                p.progress.duration,
                tuple(p.queue.upcoming),
                p.queue.loop,
                p.volume,
                p.paused,
                p.loading,
                p.radio_enabled,
                "procurando"
                if p.radio_task and not p.radio_task.done()
                else (p.radio.reason or "filtradas")
                if p.radio_enabled and p.radio and p.radio.exhausted
                else "sem referência"
                if p.radio_enabled and p.radio and not p.radio.seeds
                else "inativo",
            )

    async def get_radio_enabled(self, guild_id):
        return (
            await self.radio_preferences.get_radio_enabled(guild_id)
            if self.radio_preferences
            else False
        )

    async def set_radio_enabled(self, guild_id, enabled):
        if not self.radio_preferences:
            raise RuntimeError("Rádio indisponível.")
        await self.radio_preferences.set_radio_enabled(guild_id, enabled)
        async with self._lock(guild_id):
            p = self._players.get(guild_id)
            if not p:
                return
            p.radio_enabled = enabled
            if enabled and p.radio:
                p.radio.exhausted = False
                p.radio.cache.clear()
                self._schedule_radio(guild_id, p)
            else:
                await self._discard_radio(p)
            self._timer(guild_id, p)
            self._notify("state_changed", guild_id)

    async def _discard_radio(self, p):
        if p.radio_task:
            p.radio_task.cancel()
            p.radio_task = None
        for track in list(p.queue.upcoming):
            if track.radio_seed_title:
                p.queue.upcoming.remove(track)
                await self.cache.unpin(track)
        self._prefetch(p)

    def _schedule_radio(self, guild_id, p):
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
        p.radio_task = self._spawn(self._find_radio(guild_id, p))

    async def _find_radio(self, guild_id, p):
        try:
            track = await p.radio.choose()
            async with self._lock(guild_id):
                if (
                    self._players.get(guild_id) is not p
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
                        self._start(guild_id, p)
                    self._prefetch(p)
                self._notify("state_changed", guild_id)
        except Exception as exc:
            log.warning("Falha ao preparar rádio: %s", type(exc).__name__)
            async with self._lock(guild_id):
                if self._players.get(guild_id) is p:
                    p.radio.exhausted = True
                    p.radio.reason = "falha"
                    self._notify("state_changed", guild_id)
        finally:
            if p.radio_task is asyncio.current_task():
                p.radio_task = None
                if self._players.get(guild_id) is p:
                    self._timer(guild_id, p)
                self._notify("state_changed", guild_id)

    def _require_player(self, guild_id):
        p = self._players.get(guild_id)
        if p is None:
            raise ValueError("Não há música em reprodução neste servidor.")
        return p

    async def pause(self, guild_id):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            if p.queue.current and not p.paused:
                if not p.loading:
                    await p.output.pause()
                    p.progress.pause(self._now())
                p.paused = True
                self._timer(guild_id, p)
                self._notify("state_changed", guild_id)

    async def resume(self, guild_id):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            if p.paused:
                if not p.loading:
                    await p.output.resume()
                    p.progress.resume(self._now())
                p.paused = False
                self._timer(guild_id, p)
                self._notify("state_changed", guild_id)

    async def skip(self, guild_id):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            if p.queue.current:
                log.info("Interrompendo faixa: guild=%s motivo=pular", guild_id)
                self._invalidate(p)
                await p.output.stop()
                await self._advance(guild_id, p, skipped=True)

    async def previous(self, guild_id):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            if not p.queue.history:
                return
            if p.queue.current and p.queue.current.radio_seed_title:
                await self._discard_radio(p)
            human_total = sum(not track.radio_seed_title for track in p.queue.upcoming)
            human_total += bool(p.queue.current and not p.queue.current.radio_seed_title)
            human_total += not p.queue.history[-1].radio_seed_title
            if human_total > 500:
                raise ValueError("A fila comporta no máximo 500 faixas.")
            await self.cache.pin(p.queue.history[-1])
            log.info("Interrompendo faixa: guild=%s motivo=anterior", guild_id)
            self._invalidate(p)
            await p.output.stop()
            p.queue.previous()
            if p.queue.loop != LoopMode.OFF:
                await self._discard_radio(p)
            p.queue.upcoming.sort(key=lambda t: bool(t.radio_seed_title))
            p.paused = False
            self._start(guild_id, p)
            self._prefetch(p)
            self._notify("state_changed", guild_id)

    async def _restart(self, guild_id, p, position, reason):
        log.info("Reiniciando faixa: guild=%s motivo=%s posição=%.1f", guild_id, reason, position)
        self._invalidate(p)
        await p.output.stop()
        self._start(guild_id, p, position)
        self._notify("state_changed", guild_id)

    async def seek(self, guild_id, position):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            if not p.queue.current:
                raise ValueError("Não há faixa em reprodução.")
            p.progress.seek(position, self._now())
            await self._restart(guild_id, p, position, "seek")

    async def set_volume(self, guild_id, volume):
        if not isinstance(volume, int) or not 0 <= volume <= 100:
            raise ValueError("O volume deve estar entre 0 e 100.")
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            position = p.progress.at(self._now())
            p.volume = volume
            if p.queue.current:
                await self._restart(guild_id, p, position, "volume")
            else:
                self._notify("state_changed", guild_id)

    async def remove(self, guild_id, position):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            track = p.queue.remove(position)
            if track.radio_seed_title and p.radio:
                p.radio.reject(track)
            await self.cache.unpin(track)
            self._schedule_radio(guild_id, p)
            self._prefetch(p)
            self._notify("state_changed", guild_id)
            return track

    async def move(self, guild_id, source, destination):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            p.queue.move(source, destination)
            p.queue.upcoming.sort(key=lambda t: bool(t.radio_seed_title))
            self._prefetch(p)
            self._notify("state_changed", guild_id)

    async def shuffle(self, guild_id):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            # Fisher-Yates using the existing small RandomProvider port.
            human_count = sum(not t.radio_seed_title for t in p.queue.upcoming)
            for i in range(human_count - 1, 0, -1):
                j = self.random.choice(range(i + 1))
                p.queue.upcoming[i], p.queue.upcoming[j] = p.queue.upcoming[j], p.queue.upcoming[i]
            self._prefetch(p)
            self._notify("state_changed", guild_id)

    async def clear(self, guild_id):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            for track in p.queue.clear():
                await self.cache.unpin(track)
            self._schedule_radio(guild_id, p)
            self._prefetch(p)
            self._notify("state_changed", guild_id)

    async def set_loop(self, guild_id, mode):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            p.queue.loop = LoopMode(mode)
            if p.queue.loop != LoopMode.OFF:
                await self._discard_radio(p)
            else:
                self._schedule_radio(guild_id, p)
            self._notify("state_changed", guild_id)

    async def set_listeners(self, guild_id, count):
        if count < 0:
            raise ValueError("Número de ouvintes inválido.")
        async with self._lock(guild_id):
            p = self._players.get(guild_id)
            if p is None:
                return
            p.listeners = count
            if count:
                if not p.queue.current and p.queue.upcoming:
                    p.queue.current = p.queue.upcoming.pop(0)
                    self._start(guild_id, p)
                self._schedule_radio(guild_id, p)
            elif p.radio_task:
                p.radio_task.cancel()
                p.radio_task = None
                self._notify("state_changed", guild_id)
            self._timer(guild_id, p)

    async def _remove_player(self, guild_id, p, reason="inatividade ou falhas"):
        log.info("Desconectando player: guild=%s motivo=%s", guild_id, reason)
        self._players.pop(guild_id, None)
        self._invalidate(p)
        if p.radio_task:
            p.radio_task.cancel()
        if p.idle:
            p.idle.cancel()
        for task in p.prefetch:
            task.cancel()
        try:
            await p.output.stop()
        finally:
            try:
                await p.output.disconnect()
            finally:
                for track in ([p.queue.current] if p.queue.current else []) + p.queue.upcoming:
                    await self.cache.unpin(track)
                self._notify("disconnected", guild_id)

    async def stop(self, guild_id):
        async with self._lock(guild_id):
            p = self._require_player(guild_id)
            await self._remove_player(guild_id, p, "parar")

    async def disconnect(self, guild_id):
        async with self._lock(guild_id):
            p = self._players.get(guild_id)
            if p:
                await self._remove_player(guild_id, p, "desconexão")

    async def shutdown(self):
        self._closed = True
        for guild_id in list(self._players):
            await self.disconnect(guild_id)
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._locks.clear()
