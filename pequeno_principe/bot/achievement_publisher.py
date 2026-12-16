import logging
from datetime import UTC, datetime
from itertools import groupby

import discord

from pequeno_principe.bot.achievement_cards import AchievementCardPresenter, escape_text
from pequeno_principe.bot.card_theme import GAME_PASS, STYLES, standard_footer, truncate
from pequeno_principe.bot.message_sink import ChannelWarnings, DiscordMessageSink, resolve_channel
from pequeno_principe.bot.responses import embed, render_card
from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.cards import Card, CardAuthor
from pequeno_principe.ports.messages import Delivery
from pequeno_principe.services.batch_publisher import BatchPublisher

logger = logging.getLogger(__name__)


def _safe(value, limit=300):
    return escape_text(value, limit)


class GamePassPresenter:
    def identity(self, game):
        return f"gamepass|{game.product_id}"

    def header(self, batch, index):
        return "🎮 Novidades no Game Pass" if index == 0 else None

    def card(self, game):
        fields = []
        if game.genre:
            fields.append(("Gênero", escape_text(game.genre, 1024), True))
        if game.platforms:
            fields.append(("Plataformas", escape_text(", ".join(game.platforms), 1024), True))
        if game.store_url:
            url = game.store_url.replace(")", "%29").replace("(", "%28")
            fields.append(("Loja", f"[Abrir na loja]({url})", True))
        return Card(
            truncate("Chegou no Game Pass · " + escape_text(game.name, 230), 256),
            escape_text(game.description, 300),
            color=GAME_PASS,
            hero_url=game.image_url,
            fields=tuple(fields),
            footer=standard_footer("Game Pass"),
            timestamp=datetime.now(UTC),
        )


class DiscordAchievementPublisher:
    def __init__(self, bot, channels, presenter, sink=None, ledger=None):
        self.bot, self.channels, self.presenter = bot, channels, presenter
        self.batches = BatchPublisher(
            sink if sink is not None else DiscordMessageSink(bot, channels), ledger=ledger
        )
        self.warnings = getattr(self.batches.sink, "warnings", None) or ChannelWarnings()

    async def channel(self, guild_id, key):
        return await resolve_channel(self.bot, self.channels, guild_id, key)

    def player(self, guild, user_id):
        member = guild.get_member(user_id)
        return _safe(member.display_name) if member else f"<@{user_id}>"

    async def send(self, channel, title, lines):
        # Description limit is 4096; individual lines are bounded before batching.
        chunks, current = [], ""
        for line in lines:
            while line:
                available = 4000 - len(current) - bool(current)
                if not available:
                    chunks.append(current)
                    current = ""
                    continue
                part, line = line[:available], line[available:]
                current += ("\n" if current else "") + part
                if line:
                    chunks.append(current)
                    current = ""
        if current or not chunks:
            chunks.append(current)
        for chunk in chunks:
            await channel.send(
                embed=embed(chunk, title=title[:256]),
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def publish_session(self, session, coins=None, delivered=None):
        guild = self.bot.get_guild(session.player.guild_id)
        author = (
            self.player(guild, session.player.user_id) if guild else f"<@{session.player.user_id}>"
        )
        presenter = AchievementCardPresenter(self.presenter, author, session.title_name, coins)
        if delivered is None:

            async def delivered(batch):
                pass

        return await self.batches.publish(
            session.player.guild_id, "achievements", session.events, presenter, delivered
        )

    async def publish_milestone(self, event, coins=None):
        guild_id = event.player.guild_id
        if not await self.channels.get_channel(guild_id, "achievements"):
            return Delivery.NOT_CONFIGURED
        channel = await self.channel(event.player.guild_id, "achievements")
        if not channel:
            self.warnings.warn(guild_id, "achievements")
            return Delivery.PENDING
        guild = self.bot.get_guild(event.player.guild_id)
        amount = (coins or {}).get((event.player.platform, event.player.user_id, event.key), 0)
        player = self.player(guild, event.player.user_id) if guild else _safe(event.player.name)
        value = f"{event.value:,}".replace(",", ".")
        metric = "gamerscore" if self.presenter.label == "Xbox" else self.presenter.label
        card = Card(
            truncate(f"🏆 Marco {self.presenter.label} · {value} {self.presenter.unit}", 256),
            f"{player} alcançou {value} de {metric}.",
            color=STYLES[Rarity.LEGENDARY].color,
            fields=(("Recompensa", f"+{amount} moedas 🪙", True),) if amount else (),
            author=CardAuthor(truncate(player, 256)),
            footer=standard_footer(self.presenter.label),
            timestamp=event.occurred_at,
        )
        try:
            await channel.send(
                embed=render_card(card), allowed_mentions=discord.AllowedMentions.none()
            )
        except discord.Forbidden, discord.NotFound:
            self.warnings.warn(guild_id, "achievements")
            return Delivery.PENDING
        return Delivery.DONE

    async def publish_invite(self, invite):
        channel = await self.channel(invite.guild_id, "achievements")
        if not channel:
            return False
        guild = self.bot.get_guild(invite.guild_id)
        players = ", ".join(self.player(guild, user) for user in invite.user_ids)
        await self.send(channel, "🎮 Bora jogar!", [f"**{_safe(invite.title_name)}**: {players}"])
        return True

    async def game_pass_guilds(self):
        result = []
        for guild in self.bot.guilds:
            try:
                if await self.channels.get_channel(guild.id, "xbox"):
                    result.append(guild.id)
            except Exception as exc:
                logger.warning("%s", type(exc).__name__)
        return result

    async def publish_game_pass(self, guild_id, games, delivered=None):
        if delivered is None:

            async def delivered(batch):
                pass

        for _, group in groupby(games, key=lambda game: game.queued_at):
            result = await self.batches.publish(
                guild_id, "xbox", list(group), GamePassPresenter(), delivered
            )
            if result is not Delivery.DONE:
                return False
        return True
