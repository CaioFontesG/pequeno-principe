import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

ERROR = "Não entendi a data. Tente 'hoje 21h', 'sexta 21h' ou '25/12 20:00'."
WEEKDAYS = {
    "segunda": 0,
    "terça": 1,
    "terca": 1,
    "quarta": 2,
    "quinta": 3,
    "sexta": 4,
    "sábado": 5,
    "sabado": 5,
    "domingo": 6,
}


def parse_event_date(text: str, now: datetime) -> datetime:
    if now.tzinfo is None:
        raise ValueError(ERROR)
    match = re.fullmatch(
        r"\s*(hoje|amanhã|amanha|segunda|terça|terca|quarta|quinta|sexta|sábado|sabado|domingo|\d{1,2}/\d{1,2}(?:/\d{4})?)\s+(?:às\s+|as\s+)?(\d{1,2})(?:h(?:(\d{2}))?|:(\d{2}))\s*",
        text.lower(),
    )
    if not match:
        raise ValueError(ERROR)
    day, hour, minute_h, minute_colon = match.groups()
    try:
        hour, minute = int(hour), int(minute_h or minute_colon or 0)
        if hour > 23 or minute > 59:
            raise ValueError
        if day in ("hoje", "amanhã", "amanha"):
            date = now.date() + timedelta(days=day != "hoje")
        elif day in WEEKDAYS:
            date = now.date() + timedelta(days=(WEEKDAYS[day] - now.weekday()) % 7 or 7)
        else:
            parts = [int(part) for part in day.split("/")]
            date = datetime(parts[2] if len(parts) == 3 else now.year, parts[1], parts[0]).date()
        result = datetime.combine(date, datetime.min.time(), now.tzinfo).replace(
            hour=hour, minute=minute
        )
        if "/" in day and len(day.split("/")) == 2 and result <= now:
            result = result.replace(year=result.year + 1)
        # Reject local wall times that do not exist during a DST transition.
        if result.astimezone(UTC).astimezone(now.tzinfo).replace(fold=result.fold) != result:
            raise ValueError
        if result.astimezone(UTC) <= now.astimezone(UTC):
            raise ValueError
        return result.astimezone(UTC)
    except ValueError, OverflowError:
        raise ValueError(ERROR) from None


@dataclass(frozen=True)
class Event:
    id: int
    guild_id: int
    channel_id: int
    creator_id: int
    name: str
    description: str
    starts_at: datetime
    message_id: int | None
    reminder_sent: bool
    closed: bool
