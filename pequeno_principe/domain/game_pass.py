from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GamePassGame:
    product_id: str
    name: str
