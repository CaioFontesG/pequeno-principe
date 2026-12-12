from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AutoBet:
    bet_id: int
    guild_id: int
    game: str
    user_id: int
    puuid: str
    platform: str
    match_id: str
    closes_at: int
    give_up_at: int
    resolved: bool = False
