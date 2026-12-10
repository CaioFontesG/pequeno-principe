from pequeno_principe.domain.fun import Quote, parse_dice
from pequeno_principe.ports.core import RandomProvider
from pequeno_principe.ports.quotes import QuoteRepository


class FunService:
    def __init__(self, quotes: QuoteRepository, random: RandomProvider):
        self.quotes = quotes
        self.random = random

    async def save(self, quote: Quote) -> Quote | None:
        if not quote.content.strip():
            return None
        return await self.quotes.add(quote)

    def roll(self, expression: str):
        count, sides, modifier = parse_dice(expression)
        rolls = [self.random.choice(range(1, sides + 1)) for _ in range(count)]
        return rolls, modifier, sum(rolls) + modifier
