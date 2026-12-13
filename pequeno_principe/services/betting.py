from pequeno_principe.ports.betting import BettingRepository


class BettingService:
    def __init__(self, repository: BettingRepository):
        self.repository = repository

    async def create(self, guild_id, creator_id, question, a, b):
        question, a, b = question.strip(), a.strip(), b.strip()
        if not question or not a or not b or len(question) > 200 or max(len(a), len(b)) > 80:
            raise ValueError("Preencha a pergunta e os dois lados dentro dos limites.")
        if a.casefold() == b.casefold():
            raise ValueError("Escolha dois lados diferentes.")
        return await self.repository.create(guild_id, creator_id, question, a, b)

    async def join(self, guild_id, bet_id, user, side, amount):
        if side not in (0, 1) or type(amount) is not int or not 0 < amount <= 2**63 - 1:
            raise ValueError("Informe um valor inteiro positivo válido.")
        return await self.repository.join(guild_id, bet_id, user, side, amount)

    async def transition(self, guild_id, bet_id, user, manager, action):
        if action not in ("close", "cancel", "0", "1"):
            raise ValueError("Ação inválida.")
        return await self.repository.transition(guild_id, bet_id, user, manager, action)

    async def get_bet(self, guild_id, bet_id):
        return await self.repository.get(guild_id, bet_id)

    async def list_open_bets(self, guild_id, page=1):
        return await self.repository.list_open(guild_id, page)

    async def set_bet_message(self, guild_id, bet_id, channel, message):
        return await self.repository.set_message(guild_id, bet_id, channel, message)
