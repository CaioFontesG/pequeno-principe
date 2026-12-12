from pequeno_principe.infra.request_budget import Priority, RequestBudget


def test_budget_reservations_and_expiry():
    now = [0.0]
    budget = RequestBudget(limit=4, window=10, clock=lambda: now[0])
    assert budget.try_acquire(Priority.GAMEPASS)
    assert budget.try_acquire(Priority.GAMEPASS)
    assert not budget.try_acquire(Priority.GAMEPASS)
    assert budget.try_acquire(Priority.ACHIEVEMENTS)
    budget.observe({"X-RateLimit-Limit": "150", "X-RateLimit-Remaining": "20"})
    assert not budget.try_acquire(Priority.PRESENCE)
    assert budget.try_acquire(Priority.ACHIEVEMENTS)
    now[0] = 11
    assert budget.try_acquire(Priority.PRESENCE)
    budget.defer(5)
    assert not budget.try_acquire(Priority.ACHIEVEMENTS)
