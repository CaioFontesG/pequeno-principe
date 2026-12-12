import discord

from pequeno_principe.bot.features.betting import render, view_for


class DiscordAutoBetPublisher:
    def __init__(self, bot, betting):
        self.bot, self.betting = bot, betting

    def bot_id(self):
        return self.bot.user.id

    async def publish(self, channel_id, market):
        channel = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
        bet = await self.betting.repository.get(market.guild_id, market.bet_id)
        message = await channel.send(
            content=(
                f"Apostas abertas até <t:{int(market.closes_at)}:F> "
                f"(<t:{int(market.closes_at)}:R>)."
            ),
            embed=render(bet),
            view=view_for(bet),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        try:
            await self.betting.repository.set_message(
                market.guild_id, market.bet_id, channel_id, message.id
            )
        except Exception:
            await message.delete()
            raise

    async def refresh(self, market):
        bet = await self.betting.repository.get(market.guild_id, market.bet_id)
        channel = self.bot.get_channel(bet.channel_id) or await self.bot.fetch_channel(
            bet.channel_id
        )
        message = await channel.fetch_message(bet.message_id)
        await message.edit(
            embed=render(bet), view=view_for(bet), allowed_mentions=discord.AllowedMentions.none()
        )
