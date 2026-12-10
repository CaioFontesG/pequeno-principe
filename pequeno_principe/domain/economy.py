from dataclasses import dataclass
from math import isqrt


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
