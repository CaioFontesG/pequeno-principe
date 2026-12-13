from pequeno_principe.domain.rewards import claims_for_game_batch


class GameRewardPublisher:
    def __init__(self, publisher, rewards):
        self.publisher, self.rewards = publisher, rewards

    async def publish(self, guild_id, game, batch):
        year = self.rewards.clock.now().astimezone(self.rewards.timezone).year
        coins = await self.rewards.award(
            claims_for_game_batch(
                game,
                guild_id,
                batch,
                year,
                challenge_level_changes=batch.challenge_level_changes,
            )
        )
        await self.publisher.publish(guild_id, game, batch, coins)
