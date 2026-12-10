from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Birthday:
    guild_id: int
    user_id: int
    day: int
    month: int

    def occurrence(self, year: int) -> date:
        try:
            return date(year, self.month, self.day)
        except ValueError:
            return date(year, 2, 28)


def validate_date(day: int, month: int) -> None:
    date(2000, month, day)
