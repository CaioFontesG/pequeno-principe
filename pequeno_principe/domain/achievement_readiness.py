from datetime import datetime, timedelta

from pequeno_principe.domain.achievements import AchievementSession
from pequeno_principe.domain.play_together import normalize_title


def session_ready(session: AchievementSession, playing: str | None, now: datetime) -> bool:
    """Use occurrence times: events have no persisted insertion timestamp in migration 026."""
    if not session.events:
        return False
    if not playing or normalize_title(playing) != normalize_title(session.title_name or ""):
        return True
    times = [event.occurred_at for event in session.events]
    return now - max(times) >= timedelta(minutes=30) or now - min(times) >= timedelta(hours=3)
