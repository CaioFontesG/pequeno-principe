from pequeno_principe.domain.trivia import TriviaGame
from pequeno_principe.ports.trivia import TriviaRepository


class TriviaService:
    def __init__(self, repository: TriviaRepository, games, clock, timezone):
        self.repository, self.games, self.clock, self.timezone = repository, games, clock, timezone

    async def new_game(self, guild_id, channel_id):
        game = TriviaGame(await self.repository.random_question(guild_id))
        return game if self.games.start(guild_id, channel_id, game, 65) else None

    async def add(self, guild_id, user_id, values):
        values = [v.strip() for v in values]
        if not 1 <= len(values[0]) <= 300 or any(not 1 <= len(v) <= 80 for v in values[1:]):
            raise ValueError("Use pergunta de até 300 caracteres e respostas de até 80.")
        if len({v.casefold() for v in values[1:]}) != 4:
            raise ValueError("As quatro respostas precisam ser diferentes.")
        return await self.repository.add(guild_id, user_id, values)

    async def finish(self, guild_id, channel_id, game):
        winners = self.games.finish(guild_id, channel_id, game)
        day = self.clock.now().astimezone(self.timezone).date().isoformat()
        rewarded = []
        for user in winners:
            if user != game.question.creator_id and await self.repository.reward(
                guild_id, user, day
            ):
                rewarded.append(user)
        return winners, rewarded

    async def list_owned_questions(self, guild_id, user_id, manager):
        return await self.repository.list_owned(guild_id, user_id, manager)

    async def remove_question(self, guild_id, question_id, user_id, manager):
        return await self.repository.remove(guild_id, question_id, user_id, manager)
