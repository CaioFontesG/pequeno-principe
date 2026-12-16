from dataclasses import dataclass
from datetime import UTC, datetime

MAX_EMBEDS = 10
MAX_MESSAGE_SIZE = 6000
NONCE_RESERVE = 20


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
    url: str | None = None
    extra_image_urls: tuple[str, ...] = ()

    @property
    def embed_count(self) -> int:
        return 1 + len(self.extra_image_urls)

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


def validate_cards(cards: list[Card] | tuple[Card, ...], *, nonce: bool = False) -> None:
    """Validate Discord embed limits, reserving room for the delivery marker."""
    if sum(card.embed_count for card in cards) > MAX_EMBEDS:
        raise ValueError("too many embeds")
    if sum(card.size for card in cards) > MAX_MESSAGE_SIZE - (NONCE_RESERVE if nonce else 0):
        raise ValueError("message embeds exceed character limit")
    for card in cards:
        if (
            len(card.title) > 256
            or len(card.description) > 4096
            or len(card.footer) > 2048
            or (card.author is not None and len(card.author.name) > 256)
            or len(card.fields) > 25
            or any(
                not name or not value or len(name) > 256 or len(value) > 1024
                for name, value, _ in card.fields
            )
        ):
            raise ValueError("embed exceeds field limits")
