from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ClashTournament:
    id: int
    starts_at: datetime


@dataclass(frozen=True, slots=True)
class ClashTeam:
    id: str
    tournament_id: int
