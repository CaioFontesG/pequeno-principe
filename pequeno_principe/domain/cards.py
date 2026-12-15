from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True, slots=True)
class CardAuthor:
    name: str
    icon_url: str | None = None


@dataclass(frozen=True, slots=True)
class Card:
    title: str
    description: str
    image_url: str | None = None
    color: int | None = None
    hero_url: str | None = None
    fields: tuple[tuple[str, str, bool], ...] = ()
    standalone: bool = False
    content: str | None = None
    mention_user_ids: tuple[int, ...] = ()
    footer: str = ""
    author: CardAuthor | None = None
    timestamp: datetime | None = None

    def __post_init__(self) -> None:
        if self.timestamp is not None:
            if self.timestamp.utcoffset() is None:
                raise ValueError("timestamp must be timezone-aware")
            object.__setattr__(self, "timestamp", self.timestamp.astimezone(UTC))

    @property
    def size(self) -> int:
        return (
            len(self.title)
            + len(self.description)
            + len(self.footer)
            + (len(self.author.name) if self.author else 0)
            + sum(len(name) + len(value) for name, value, _ in self.fields)
        )
