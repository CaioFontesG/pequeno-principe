from pequeno_principe.domain.word_games import WordGame


class WordGames:
    duration = 600

    def __init__(self, games, rewards, words, clock, timezone, random):
        self.games, self.rewards, self.words = games, rewards, words
        self.clock, self.timezone, self.random = clock, timezone, random

    def start(self, guild_id, channel_id, owner, kind, *, opening=False):
        game = WordGame(kind, self.random.choice(self.words[kind]), owner)
        duration = float("inf") if opening else self.duration
        return game if self.games.start(guild_id, channel_id, game, duration) else None

    async def play(self, guild_id, channel_id, user_id, move):
        game = self.games.get(guild_id, channel_id)
        if not isinstance(game, WordGame):
            raise ValueError("Não há jogo de palavras neste canal.")
        game.play(user_id, move)
        rewarded = False
        if game.finished:
            self.games.finish(guild_id, channel_id, game)
            if game.winner:
                day = self.clock.now().astimezone(self.timezone).date().isoformat()
                rewarded = await self.rewards.reward(guild_id, user_id, day, game.kind)
        else:
            self.games.touch(guild_id, channel_id, game, self.duration)
        return game, rewarded
