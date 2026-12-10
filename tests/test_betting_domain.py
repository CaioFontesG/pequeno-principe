from pequeno_principe.domain.betting import parimutuel_payout


def test_payout_distributes_remainder_without_losing_money():
    stakes = {1: (0, 1), 2: (0, 1), 3: (1, 3)}
    assert parimutuel_payout(stakes, 0) == {1: 3, 2: 2}


def test_payout_refunds_when_nobody_wins():
    stakes = {1: (0, 2), 2: (0, 3)}
    assert parimutuel_payout(stakes, 1) == {1: 2, 2: 3}
