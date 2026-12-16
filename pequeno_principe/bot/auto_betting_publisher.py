import discord

from pequeno_principe.bot.features.betting import render, view_for


class DiscordAutoBetPublisher:
    def __init__(self, bot, betting):
        self.bot, self.betting = bot, betting

    def bot_id(self):
        return self.bot.user.id

    async def publish(self, channel_id, market):
        channel = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
        bet = await self.betting.get_bet(market.guild_id, market.bet_id)
        message = await channel.send(
            embed=render(bet, market.closes_at),
            view=view_for(bet),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        try:
            await self.betting.set_bet_message(
                market.guild_id, market.bet_id, channel_id, message.id
            )
        except Exception:
            await message.delete()
            raise

    async def refresh(self, market):
        bet = await self.betting.get_bet(market.guild_id, market.bet_id)
        channel = self.bot.get_channel(bet.channel_id) or await self.bot.fetch_channel(
            bet.channel_id
        )
        message = await channel.fetch_message(bet.message_id)
        await message.edit(
            content=None,
            embed=render(bet, market.closes_at),
            view=view_for(bet),
            allowed_mentions=discord.AllowedMentions.none(),
        )
