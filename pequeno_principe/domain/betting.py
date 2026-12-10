def parimutuel_payout(stakes: dict[int, tuple[int, int]], winning_side: int) -> dict[int, int]:
    """Distribute the pot proportionally, with largest remainders and stable user-id ties."""
    if winning_side not in (0, 1) or not stakes:
        raise ValueError("Aposta inválida.")
    for side, amount in stakes.values():
        if side not in (0, 1) or type(amount) is not int or amount <= 0:
            raise ValueError("Aposta inválida.")
    winners = {user: amount for user, (side, amount) in stakes.items() if side == winning_side}
    if not winners:
        return {user: amount for user, (_, amount) in stakes.items()}
    pot = sum(amount for _, amount in stakes.values())
    total = sum(winners.values())
    shares = {user: divmod(pot * amount, total) for user, amount in winners.items()}
    payouts = {user: quotient for user, (quotient, _) in shares.items()}
    remainder = pot - sum(payouts.values())
    for user in sorted(shares, key=lambda user: (-shares[user][1], user))[:remainder]:
        payouts[user] += 1
    return payouts
