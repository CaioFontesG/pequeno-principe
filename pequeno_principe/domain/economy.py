from dataclasses import dataclass
from math import isqrt

DAILY_BASE = 100
DAILY_BONUS = 10
DAILY_BONUS_DAYS = 7
MESSAGE_COOLDOWN_SECONDS = 60


def daily_reward(streak: int) -> int:
    return DAILY_BASE + min(max(streak - 1, 0), DAILY_BONUS_DAYS) * DAILY_BONUS


def level(xp: int) -> int:
    return isqrt(max(0, xp) // 100)


@dataclass(frozen=True)
class Reward:
    xp: int
    coins: int


class MessageReward:
    def calculate(self, count: int) -> Reward:
        return Reward(count * 10, count * 2)


class VoiceReward:
    def calculate(self, minutes: int) -> Reward:
        return Reward(minutes * 2, minutes)
