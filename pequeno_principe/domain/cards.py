from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Card:
    title: str
    description: str
    image_url: str | None = None
