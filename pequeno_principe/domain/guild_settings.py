from dataclasses import dataclass
from enum import StrEnum


class ChannelKind(StrEnum):
    QUOTES = "quotes"
    WELCOME = "welcome"
    ANNOUNCEMENTS = "announcements"

    @property
    def column(self) -> str:
        return f"{self.value}_channel_id"


@dataclass(frozen=True, slots=True)
class GuildSettings:
    guild_id: int
    quotes_channel_id: int | None = None
    welcome_channel_id: int | None = None
    announcements_channel_id: int | None = None
