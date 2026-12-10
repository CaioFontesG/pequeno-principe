import re
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class Reminder:
    id: int
    guild_id: int
    channel_id: int
    user_id: int
    text: str
    due_at: datetime


def parse_duration(value: str) -> timedelta:
    value = value.strip().lower()
    parts = list(re.finditer(r"(\d+)(min|m|h|d)", value))
    if not parts or "".join(part.group() for part in parts) != value:
        raise ValueError("Use um tempo como 10m, 2h30m ou 1d12h.")
    seconds = sum(int(p[1]) * {"min": 60, "m": 60, "h": 3600, "d": 86400}[p[2]] for p in parts)
    if not 60 <= seconds <= 365 * 86400:
        raise ValueError("Escolha um tempo entre 1 minuto e 1 ano (365 dias).")
    return timedelta(seconds=seconds)
