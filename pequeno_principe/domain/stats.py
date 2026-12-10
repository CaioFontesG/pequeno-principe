from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Activity:
    user_id: int
    messages: int
    voice_seconds: int


def start_day(period: str, today: date) -> date | None:
    if period == "hoje":
        return today
    if period in ("7", "30"):
        return today - timedelta(days=int(period) - 1)
    if period == "ano":
        return today.replace(month=1, day=1)
    return None


def highlights(rows):
    active = [
        (date.fromisoformat(day), messages, seconds)
        for day, messages, seconds in rows
        if messages or seconds
    ]
    if not active:
        return None
    # Activity is measured by messages, with call time as a tie-breaker.
    best = max(active, key=lambda row: (row[1], row[2], -row[0].toordinal()))
    months = {}
    longest = streak = 0
    previous = None
    for day, messages, seconds in active:
        key = day.month
        old = months.get(key, (0, 0))
        months[key] = (old[0] + messages, old[1] + seconds)
        streak = streak + 1 if previous and day - previous == timedelta(days=1) else 1
        longest = max(longest, streak)
        previous = day
    month = max(months, key=lambda key: (*months[key], -key))
    return best[0], month, longest
