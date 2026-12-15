from collections import deque
from datetime import UTC, datetime

import pytest

from pequeno_principe.domain.achievements import LinkedPlayer
from pequeno_principe.infra.request_budget import Priority, RequestBudget
from pequeno_principe.services.polling_schedules import (
    AdaptiveBudgetSchedule,
    FixedIntervalSchedule,
)


def player(number, guild=1):
    return LinkedPlayer(guild, number, "xbox", str(number), str(number), datetime.now(UTC))


class WindowBudget:
    def __init__(self):
        self.now = 0
        self.calls = deque()

    def remaining(self):
        while self.calls and self.calls[0] <= self.now - 3600:
            self.calls.popleft()
        return 120 - len(self.calls)

    def spend(self, amount):
        assert self.remaining() >= amount
        self.calls.extend([self.now] * amount)


@pytest.mark.parametrize("interval", [60, 300])
def test_fixed(interval):
    schedule = FixedIntervalSchedule(interval)
    players = [player(2), player(1)]
    schedule.attempted(["1"], 0)
    assert schedule.presence_due(0)
    assert schedule.due(players, interval - 1) == [players[0]]
    assert schedule.due(players, interval) == [players[0], players[1]]
    schedule.forget_except(["1"])
    schedule.attempted(["2"], interval)
    schedule.forget_except(["1"])
    assert schedule.due(players, interval)[0] == players[0]


@pytest.mark.parametrize("count", [1, 5, 30])
def test_adaptive_six_hour_budget(count):
    budget = WindowBudget()
    schedule = AdaptiveBudgetSchedule(budget.remaining)
    players = [player(i) for i in range(count)]
    for now in range(0, 6 * 3600 + 1, 60):
        budget.now = now
        if schedule.presence_due(now):
            budget.spend((count + 49) // 50)
            schedule.observe_presence({p.player_id: "game" for p in players}, now)
        due = schedule.due(players, now)
        budget.spend(2 * len(due))
        schedule.attempted((p.player_id for p in due), now)
        assert budget.remaining() >= 0
        if count == 1:
            assert bool(due) == (now % 300 == 0)


def test_adaptive_presence_order_expiry_and_unlink():
    schedule = AdaptiveBudgetSchedule(lambda: 120)
    online, offline = player(1), player(2)
    duplicate = player(1, guild=2)
    schedule.attempted(["1", "2"], 0)
    schedule.observe_presence({"1": "game"}, 1800)
    assert schedule.due([offline, duplicate, online], 1800) == [online, duplicate, offline]
    schedule.attempted(["1", "2"], 1800)
    assert schedule.due([offline, online], 2401) == []
    schedule.observe_presence({"1": "game"}, 1000)
    schedule.attempted(["1"], 1000)
    schedule.observe_presence({}, 1060)
    assert schedule.due([online], 1060) == [online]
    schedule.attempted(["1"], 1060)
    assert schedule.due([online], 1060) == []
    schedule.forget_except(["2"])
    assert schedule.due([online], 1060) == [online]


def test_presence_failure_and_reserve():
    remaining = [20]
    schedule = AdaptiveBudgetSchedule(lambda: remaining[0])
    assert not schedule.presence_due(0)
    remaining[0] = 21
    assert schedule.presence_due(0)
    schedule.observe_presence(None, 0)
    assert not schedule.presence_due(60)
    assert schedule.presence_due(300)


def test_offline_interval():
    schedule = AdaptiveBudgetSchedule(lambda: 120)
    linked = player(1)
    schedule.observe_presence({}, 0)
    schedule.attempted(["1"], 0)
    assert schedule.due([linked], 1799) == []
    assert schedule.due([linked], 1800) == [linked]


def test_request_budget_remaining():
    now = [0]
    budget = RequestBudget(limit=4, window=10, clock=lambda: now[0])
    assert budget.remaining(Priority.GAMEPASS) == 2
    assert budget.try_acquire(Priority.GAMEPASS)
    assert budget.remaining(Priority.GAMEPASS) == 1
    budget.observe({"X-RateLimit-Remaining": "3"})
    assert budget.remaining() == 1
    assert budget.remaining() == 1
    assert budget.try_acquire(Priority.ACHIEVEMENTS)
    assert budget.remaining() == 0
    now[0] = 10
    assert budget.remaining() == 4
    budget.defer(5)
    assert budget.remaining() == 0
    now[0] = 15
    assert budget.remaining() == 4
