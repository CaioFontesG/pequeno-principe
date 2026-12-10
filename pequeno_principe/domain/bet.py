from dataclasses import dataclass


@dataclass(frozen=True)
class Bet:
    id: int
    guild_id: int
    creator_id: int
    question: str
    side_a: str
    side_b: str
    status: str
    channel_id: int | None
    message_id: int | None
    stakes: dict[int, tuple[int, int]]
