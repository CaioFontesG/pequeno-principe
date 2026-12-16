from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GamePassGame:
    product_id: str
    name: str
    description: str | None = None
    genre: str | None = None
    platforms: tuple[str, ...] | None = None
    store_url: str | None = None
    image_url: str | None = None
    queued_at: str | None = None
