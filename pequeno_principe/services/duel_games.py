from pequeno_principe.ports.core import RandomProvider
from pequeno_principe.ports.duel_games import GameEscrows


class DuelGames:
    def __init__(self, escrows: GameEscrows, random: RandomProvider):
        self.escrows, self.random = escrows, random

    def validate(self, first, second, bot, amount, *, duel=False):
        if first == second or bot:
            raise ValueError("Escolha outra pessoa que não seja um bot!")
        if type(amount) is not int or amount < (1 if duel else 0) or amount > (2**63 - 1) // 2:
            raise ValueError("Informe uma aposta inteira válida.")

    def winner(self, first, second):
        return self.random.choice((first, second))
