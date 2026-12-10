import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Quote:
    id: int
    guild_id: int
    channel_id: int
    message_id: int
    author_id: int
    author_name: str
    content: str


def parse_dice(expression: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"\s*(\d{1,2})d(\d{1,4})([+-]\d{1,4})?\s*", expression.lower())
    if not match:
        raise ValueError("Use algo como 2d6+1.")
    count, sides, modifier = int(match[1]), int(match[2]), int(match[3] or 0)
    if not 1 <= count <= 20 or not 2 <= sides <= 1000 or abs(modifier) > 1000:
        raise ValueError("Use de 1 a 20 dados, de 2 a 1000 faces e bônus até 1000.")
    return count, sides, modifier
