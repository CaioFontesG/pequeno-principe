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
        return cls(token, db, timezone, levels[level_name], Path(cookies) if cookies else None)
