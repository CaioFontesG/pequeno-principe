import asyncio
import logging
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

import yt_dlp

from pequeno_principe.domain.music_errors import MusicError, YouTubeAuthRequired
from pequeno_principe.domain.music_links import LinkKind, classify
from pequeno_principe.domain.music_queue import ResolvedTracks, Track

log = logging.getLogger(__name__)

_AUTH_PATTERNS = (
    "sign in to confirm you're not a bot",
    "sign in to confirm you are not a bot",
    "cookies are no longer valid",
    "the provided youtube account cookies are no longer valid",
    "cookies are invalid",
    "invalid cookies",
)


def _is_auth_message(message: str) -> bool:
    message = re.sub(
        r"^(?:WARNING: |ERROR: )?(?:\[youtube[^]]*\] (?:[^:\n]*: )?)?",
        "",
        message,
        flags=re.I,
    )
    return any(message.casefold().startswith(pattern) for pattern in _AUTH_PATTERNS)


def classify_ytdlp_error(error: Exception) -> MusicError:
    if _is_auth_message(str(error)):
        return YouTubeAuthRequired("O YouTube bloqueou o pedido.")
    return MusicError("Não foi possível buscar esta música. Tente novamente.")


class _SafeYTDLPLogger:
    def __init__(self):
        self.auth_warning = False

    def debug(self, message):
        pass

    def warning(self, message):
        self.auth_warning |= _is_auth_message(message)
        log.warning("O yt-dlp informou um aviso durante o processamento.")

    def error(self, message):
        log.warning("O yt-dlp informou uma falha durante o processamento.")


def ytdlp_options() -> dict:
    options = {
        "quiet": True,
        "no_warnings": True,
        "logger": _SafeYTDLPLogger(),
        "allowed_extractors": [r"(?i)youtube(?::.*)?", r"(?i)soundcloud(?::.*)?"],
    }
    runtime = shutil.which("deno") or shutil.which("node")
    if not runtime:
        try:
            import deno

            runtime = deno.find_deno_bin()
        except ImportError:
            pass
    if runtime:
        options["js_runtimes"] = {Path(runtime).stem: {"path": runtime}}
    return options


@contextmanager
def writable_ytdlp_options(cookies: Path | None = None):
    with tempfile.TemporaryDirectory() as directory:
        options = ytdlp_options()
        if cookies:
            source = Path(cookies)
            if source.is_file():
                destination = Path(directory) / "cookies.txt"
                shutil.copyfile(source, destination)
                options["cookiefile"] = str(destination)
            else:
                log.warning("Arquivo de cookies yt-dlp não encontrado.")
        yield options


class YTDLPResolver:
    def __init__(self, *, playlist_limit=100, max_track_minutes=30, cookies=None, factory=None):
        self.playlist_limit = playlist_limit
        self.max_duration = max_track_minutes * 60
        self.cookies = cookies
        self.factory = factory or yt_dlp.YoutubeDL
        self.semaphore = asyncio.Semaphore(2)

    def _extract(self, query, extra):
        with writable_ytdlp_options(self.cookies) as options:
            options.update(extra)
            try:
                with self.factory(options) as ydl:
                    return ydl.extract_info(query, download=False)
            except Exception as exc:
                if options["logger"].auth_warning:
                    raise YouTubeAuthRequired("O YouTube bloqueou o pedido.") from None
                raise classify_ytdlp_error(exc) from None

    async def extract(self, query, extra=None):
        try:
            async with self.semaphore:
                return await asyncio.to_thread(self._extract, query, extra or {})
        except MusicError:
            raise
        except Exception as exc:
            raise classify_ytdlp_error(exc) from None

    def track_from_entry(self, entry, requester):
        if (
            not entry
            or entry.get("is_live")
            or entry.get("live_status") in {"is_live", "is_upcoming"}
        ):
            raise MusicError("Transmissões ao vivo não são permitidas.")
        duration = entry.get("duration")
        if duration and duration > self.max_duration:
            raise MusicError("A faixa excede a duração máxima permitida.")
        extractor = (
            entry.get("ie_key") or entry.get("extractor_key") or entry.get("extractor") or ""
        ).lower()
        extractor = (
            "youtube"
            if extractor.startswith("youtube")
            else "soundcloud"
            if extractor.startswith("soundcloud")
            else ""
        )
        identifier = entry.get("id") or ""
        url = entry.get("webpage_url") or entry.get("original_url") or entry.get("url", "")
        if extractor == "youtube" and identifier and url in {"", identifier}:
            url = "https://www.youtube.com/watch" + f"?v={identifier}"
        if classify(url) != LinkKind.TRACK:
            raise MusicError("O resultado contém um link de faixa inválido.")
        if not extractor or not identifier:
            raise MusicError("O resultado não contém identificador de faixa válido.")
        thumbnails = entry.get("thumbnails") or []
        candidates = [t for t in thumbnails if isinstance(t, dict) and t.get("url")]
        thumbnail = (
            max(candidates, key=lambda t: (t.get("width") or 0) * (t.get("height") or 0))["url"]
            if candidates
            else entry.get("thumbnail") or ""
        )
        return Track(
            entry.get("title") or "Sem título",
            url,
            requester,
            extractor,
            identifier,
            duration,
            entry.get("artist") or entry.get("channel") or entry.get("uploader") or "",
            thumbnail,
        )

    async def search(self, query, limit=10):
        if classify(query) != LinkKind.SEARCH:
            return ()
        info = await self.extract(
            f"ytsearch{min(max(1, limit), 25)}:{query}", {"extract_flat": True}
        )
        tracks = []
        for entry in (info or {}).get("entries", []):
            try:
                tracks.append(self.track_from_entry(entry, 0))
            except MusicError:
                continue
        return tracks

    async def resolve(self, query, requester_id):
        kind = classify(query)
        if kind == LinkKind.SEARCH:
            from dataclasses import replace

            return ResolvedTracks(
                replace(track, requester_id=requester_id) for track in await self.search(query, 1)
            )
        if kind not in {LinkKind.TRACK, LinkKind.PLAYLIST}:
            raise MusicError(
                "Esse link não é suportado. Cole um link do YouTube/SoundCloud "
                "ou busque pelo título."
            )
        info = await self.extract(
            query, {"extract_flat": kind == LinkKind.PLAYLIST, "playlistend": self.playlist_limit}
        )
        entries = (info or {}).get("entries", []) if kind == LinkKind.PLAYLIST else [info]
        tracks = ResolvedTracks()
        for entry in list(entries)[: self.playlist_limit]:
            try:
                tracks.append(self.track_from_entry(entry, requester_id))
            except MusicError:
                if kind != LinkKind.PLAYLIST:
                    raise
                tracks.skipped += 1
        for track in tracks:
            log.info(
                "Faixa resolvida: título=%r extrator=%s id=%s duração=%s",
                track.title,
                track.extractor,
                track.id,
                track.duration,
            )
        return tracks

    async def stream_url(self, track):
        if classify(track.url) != LinkKind.TRACK:
            raise MusicError("Link de música inválido.")
        info = await self.extract(
            track.url,
            {"format": "bestaudio[acodec=opus][ext=webm]/bestaudio/best", "noplaylist": True},
        )
        self.track_from_entry(info, track.requester_id)
        url = info.get("url")
        if not url or not url.startswith(("https://", "http://")):
            raise MusicError("Não foi possível obter o áudio da faixa.")
        return url
