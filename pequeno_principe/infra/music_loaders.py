import asyncio
import contextlib
import logging
import os
import threading
from pathlib import Path

import yt_dlp

from pequeno_principe.domain.music_errors import MusicError, YouTubeAuthRequired
from pequeno_principe.domain.music_links import LinkKind, classify
from pequeno_principe.infra.music_ytdlp import classify_ytdlp_error, writable_ytdlp_options
from pequeno_principe.ports.music import MusicCacheManager, TrackLoader

log = logging.getLogger(__name__)


class StreamTrackLoader:
    def __init__(self, resolver):
        self.resolver = resolver

    async def load(self, track):
        return await self.resolver.stream_url(track)


class DownloadTrackLoader:
    def __init__(
        self,
        cache: MusicCacheManager,
        stream: TrackLoader,
        *,
        max_size=200 * 1024**2,
        cookies=None,
        factory=None,
    ):
        self.cache, self.stream, self.max_size, self.cookies = cache, stream, max_size, cookies
        self.factory = factory or yt_dlp.YoutubeDL
        self.semaphore = asyncio.Semaphore(2)
        self.pending = {}
        self.waiters = {}

    async def load(self, track):
        key = (track.extractor, track.id)
        task = self.pending.get(key)
        if task is not None and task.cancelling():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
            except Exception:
                pass
            if self.pending.get(key) is task and self.waiters.get(key) == 0:
                self.pending.pop(key, None)
                self.waiters.pop(key, None)
            return await self.load(track)
        if task is None:
            task = asyncio.create_task(self._load(track))
            self.pending[key] = task
            self.waiters[key] = 0
        self.waiters[key] += 1
        try:
            return await asyncio.shield(task)
        finally:
            self.waiters[key] -= 1
            if self.waiters[key] == 0:
                if not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await task
                if self.pending.get(key) is task:
                    self.pending.pop(key, None)
                    self.waiters.pop(key, None)

    async def _load(self, track):
        path = await self.cache.lookup(track)
        if path is not None:
            log.info(
                "Cache de música: caminho=%s tamanho=%s",
                path,
                (await asyncio.to_thread(path.stat)).st_size,
            )
            return str(path)
        path = self.cache.destination(track)
        if classify(track.url) != LinkKind.TRACK:
            raise MusicError("Link de música inválido.")
        async with self.semaphore:
            if not await self.cache.reserve(self.max_size):
                return await self.stream.load(track)
            part = Path(str(path) + ".part")
            cancelled = threading.Event()
            try:

                def download():
                    downloaded_paths = []

                    def progress(status):
                        if cancelled.is_set():
                            raise MusicError("Download cancelado.")
                        if (status.get("downloaded_bytes") or 0) > self.max_size:
                            raise MusicError("A faixa excede o tamanho máximo.")
                        if status.get("status") == "finished" and status.get("filename"):
                            downloaded_paths.append(Path(status["filename"]))

                    with writable_ytdlp_options(self.cookies) as options:
                        options.update(
                            {
                                "format": "bestaudio[acodec=opus][ext=webm]/bestaudio/best",
                                "outtmpl": str(part) + ".%(ext)s",
                                "nopart": True,
                                "noplaylist": True,
                                "max_filesize": self.max_size,
                                "progress_hooks": [progress],
                            }
                        )
                        try:
                            with self.factory(options) as ydl:
                                ydl.download([track.url])
                        except Exception as exc:
                            if options["logger"].auth_warning:
                                raise YouTubeAuthRequired("O YouTube bloqueou o pedido.") from None
                            if isinstance(exc, MusicError):
                                raise
                            raise classify_ytdlp_error(exc) from None
                    candidates = [
                        candidate
                        for candidate in downloaded_paths
                        if candidate.parent == part.parent
                        and candidate.name.startswith(part.name + ".")
                    ]
                    candidates += [part, *part.parent.glob(part.name + ".*")]
                    candidates = list(dict.fromkeys(candidates))
                    files = [candidate for candidate in candidates if candidate.is_file()]
                    if len(files) != 1:
                        raise MusicError("Não foi possível localizar o áudio baixado.")
                    downloaded = files[0]
                    if downloaded.stat().st_size > self.max_size:
                        raise MusicError("A faixa excede o tamanho máximo.")
                    os.replace(downloaded, path)

                worker = asyncio.create_task(asyncio.to_thread(download))
                try:
                    await asyncio.shield(worker)
                except asyncio.CancelledError:
                    cancelled.set()
                    with contextlib.suppress(Exception):
                        await worker
                    raise
                except MusicError:
                    raise
                except Exception as exc:
                    raise classify_ytdlp_error(exc) from None
                size = (await asyncio.to_thread(path.stat)).st_size
                await self.cache.store(track, size)
                log.info("Download de música concluído: caminho=%s tamanho=%s", path, size)
                await self.cache.cleanup()
                return str(path)
            finally:

                def remove_parts():
                    part.unlink(missing_ok=True)
                    for candidate in part.parent.glob(part.name + ".*"):
                        candidate.unlink(missing_ok=True)

                await asyncio.to_thread(remove_parts)
                await self.cache.release(self.max_size)
