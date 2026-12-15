import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Settings:
    discord_token: str = field(repr=False)
    database_path: Path
    timezone: ZoneInfo
    log_level: int
    ytdlp_cookies: Path | None
    music_cache_dir: Path = Path("music_cache")
    music_cache_ttl: int = 7
    music_cache_max_gb: float = 2
    music_cache_min_free_gb: float = 2
    music_playlist_limit: int = 100
    music_mode: str = "download"
    music_max_track_minutes: int = 30
    riot_api_key: str | None = field(default=None, repr=False)
    tft_data_source: str = "riot_api"
    riot_lol_api_key: str | None = field(default=None, repr=False)
    lol_data_source: str = "riot_api"
    openxbl_api_key: str | None = field(default=None, repr=False)
    xbox_data_source: str = "openxbl"
    steam_api_key: str | None = field(default=None, repr=False)
    steam_data_source: str = "web_api"
    steam_poll_seconds: int = 300
    steam_poll_strategy: str = "fixed"
    xbox_poll_strategy: str = "adaptive"

    @classmethod
    def from_env(cls, *, load_file: bool = True) -> Settings:
        if load_file:
            load_dotenv(ROOT / ".env")
        token = os.getenv("DISCORD_TOKEN", "").strip()
        if not token:
            raise ConfigError("DISCORD_TOKEN é obrigatório.")
        zone = os.getenv("TIMEZONE", "America/Sao_Paulo").strip()
        try:
            timezone = ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ConfigError("TIMEZONE deve ser um fuso horário IANA válido.") from exc
        level_name = os.getenv("LOG_LEVEL", "INFO").upper().strip()
        levels = {
            name: getattr(logging, name)
            for name in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
        }
        if level_name not in levels:
            raise ConfigError("LOG_LEVEL inválido.")
        path = os.getenv("DATABASE_PATH", "data/pequeno_principe.db").strip()
        if not path:
            raise ConfigError("DATABASE_PATH não pode estar vazio.")
        db = Path(path)
        if not db.is_absolute():
            db = ROOT / db
        cookies = os.getenv("YTDLP_COOKIES", "").strip()

        def positive(name: str, default: str, convert):
            try:
                value = convert(os.getenv(name, default))
                if not 0 < value < float("inf"):
                    raise ValueError
                return value
            except ValueError as exc:
                raise ConfigError(f"{name} deve ser um número positivo válido.") from exc

        cache = os.getenv("MUSIC_CACHE_DIR", "").strip()
        cache_dir = Path(cache) if cache else db.parent / "music_cache"
        if not cache_dir.is_absolute():
            cache_dir = ROOT / cache_dir
        mode = os.getenv("MUSIC_MODE", "download").strip().lower()
        if mode not in {"download", "stream"}:
            raise ConfigError("MUSIC_MODE deve ser download ou stream.")
        tft_data_source = os.getenv("TFT_DATA_SOURCE", "riot_api").strip().lower()
        if tft_data_source != "riot_api":
            raise ConfigError("TFT_DATA_SOURCE deve ser riot_api.")
        lol_data_source = os.getenv("LOL_DATA_SOURCE", "riot_api").strip().lower()
        if lol_data_source != "riot_api":
            raise ConfigError("LOL_DATA_SOURCE deve ser riot_api.")
        xbox_data_source = os.getenv("XBOX_DATA_SOURCE", "openxbl").strip().lower()
        if xbox_data_source != "openxbl":
            raise ConfigError("XBOX_DATA_SOURCE deve ser openxbl.")
        steam_data_source = os.getenv("STEAM_DATA_SOURCE", "web_api").strip().lower()
        if steam_data_source != "web_api":
            raise ConfigError("STEAM_DATA_SOURCE deve ser web_api.")
        try:
            steam_poll_seconds = int(os.getenv("STEAM_POLL_SECONDS", "300"))
            if steam_poll_seconds < 60:
                raise ValueError
        except ValueError as exc:
            raise ConfigError("STEAM_POLL_SECONDS deve ser um inteiro de pelo menos 60.") from exc
        steam_poll_strategy = os.getenv("STEAM_POLL_STRATEGY", "fixed").strip().lower()
        if steam_poll_strategy != "fixed":
            raise ConfigError("STEAM_POLL_STRATEGY deve ser fixed.")
        xbox_poll_strategy = os.getenv("XBOX_POLL_STRATEGY", "adaptive").strip().lower()
        if xbox_poll_strategy != "adaptive":
            raise ConfigError("XBOX_POLL_STRATEGY deve ser adaptive.")
        return cls(
            token,
            db,
            timezone,
            levels[level_name],
            Path(cookies) if cookies else None,
            cache_dir,
            positive("MUSIC_CACHE_TTL", "7", int),
            positive("MUSIC_CACHE_MAX_GB", "2", float),
            positive("MUSIC_CACHE_MIN_FREE_GB", "2", float),
            positive("MUSIC_PLAYLIST_LIMIT", "100", int),
            mode,
            positive("MUSIC_MAX_TRACK_MINUTES", "30", int),
            os.getenv("RIOT_TFT_API_KEY", "").strip()
            or os.getenv("RIOT_API_KEY", "").strip()
            or None,
            tft_data_source,
            os.getenv("RIOT_LOL_API_KEY", "").strip() or None,
            lol_data_source,
            os.getenv("OPENXBL_API_KEY", "").strip() or None,
            xbox_data_source,
            os.getenv("STEAM_API_KEY", "").strip() or None,
            steam_data_source,
            steam_poll_seconds,
            steam_poll_strategy,
            xbox_poll_strategy,
        )
