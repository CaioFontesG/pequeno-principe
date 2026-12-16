from dataclasses import dataclass, replace

import discord

from pequeno_principe.bot.card_theme import truncate
from pequeno_principe.bot.message_sink import DiscordMessageSink
from pequeno_principe.bot.responses import embed
from pequeno_principe.domain.cards import CardAuthor
from pequeno_principe.ports.messages import Delivery
from pequeno_principe.services.batch_publisher import BatchPublisher


@dataclass(frozen=True)
class Publication:
    channel: str
    keys: tuple[str, ...]
    title: str
    value: str
    grouped: bool = False
    cards: tuple = ()
    card_users: tuple[int, ...] = ()
    author_users: tuple[int, ...] = ()


class DiscordGamePublisher:
    def __init__(self, bot, repository, presenter, ledger=None):
        self.bot, self.store, self.presenter = bot, repository, presenter
        self.batches = BatchPublisher(DiscordMessageSink(bot, repository), ledger=ledger)

    async def channel(self, guild_id, key):
        guild = self.bot.get_guild(guild_id)
        channel_id = await self.store.get_channel(guild_id, key)
        return guild.get_channel(channel_id) if guild and channel_id else None

    async def send(self, channel, guild_id, game, keys, message):
        await channel.send(embed=message, allowed_mentions=discord.AllowedMentions.none())
        for key in keys:
            await self.store.mark_delivered(guild_id, game, key)

    async def publish(self, guild_id, game, batch, coins=None):
        channels = {}
        fields, keys = [], []
        group_channel = None
        pending_cards = []
        pending_channel = None

        async def flush_cards():
            if not pending_cards:
                return

            class CardPresenter:
                def identity(self, item):
                    return "|".join(item[2]) + item[3]

                def card(self, item):
                    return item[0]

                def header(self, batch, index):
                    label = "LoL" if game == "lol" else game.upper()
                    return f"🏅 Destaques de {label}" + (" · continuação" if index else "")

            counts = {}
            for _, identity, _delivery_keys, _suffix in pending_cards:
                counts[identity] = counts.get(identity, 0) + 1

            async def delivered(items):
                for _, identity, delivery_keys, _suffix in items:
                    counts[identity] -= 1
                    if counts[identity] == 0:
                        for key in delivery_keys:
                            await self.store.mark_delivered(guild_id, game, key)

            # Player cards need independent ledger identities even when a later
            # collection discovers another participant in the same match.
            batcher = self.batches
            if pending_cards[0][3].startswith(":player:") and batcher.ledger is not None:
                batcher = BatchPublisher(batcher.sink, size=1, ledger=batcher.ledger)
            outcome = await batcher.publish(
                guild_id, pending_channel, pending_cards, CardPresenter(), delivered
            )
            if outcome is Delivery.PENDING:
                raise RuntimeError("Entrega de cards de jogo pendente")
            pending_cards.clear()

        async def flush():
            if fields:
                message = embed("", title=self.presenter.matches_title)
                for name, value in fields:
                    message.add_field(name=name, value=value, inline=False)
                await self.send(group_channel, guild_id, game, keys, message)
                fields.clear()
                keys.clear()

        publications = (
            self.presenter.publications(batch)
            if coins is None
            else self.presenter.publications(batch, coins)
        )
        async for post in publications:
            if post.channel not in channels:
                channels[post.channel] = await self.channel(guild_id, post.channel)
            channel = channels[post.channel]
            if not channel:
                if await self.store.get_channel(guild_id, post.channel):
                    raise RuntimeError("Canal de jogo indisponível")
                continue
            # Presenters produce independently deduplicated posts.
            remaining = [
                key for key in post.keys if not await self.store.was_delivered(guild_id, game, key)
            ]
            if not remaining:
                continue
            if post.cards:
                await flush()
                # Keep each publication's batch stable when earlier posts were delivered.
                await flush_cards()
                pending_channel = post.channel
                identity = object()
                guild = self.bot.get_guild(guild_id)
                for index, card in enumerate(post.cards):
                    users = post.card_users or post.author_users
                    if index < len(users):
                        user_id = users[index]
                        member = getattr(guild, "get_member", lambda _: None)(user_id)
                        if member is not None:
                            avatar = getattr(member, "display_avatar", None)
                            name = getattr(member, "display_name", None) or card.author.name
                            card = replace(
                                card,
                                author=CardAuthor(name[:256], str(avatar.url) if avatar else None),
                                fields=tuple(
                                    (
                                        field,
                                        truncate(discord.utils.escape_markdown(name[:256]), 100)
                                        or "Jogador",
                                        inline,
                                    )
                                    if field == "MVP do grupo"
                                    else (field, value, inline)
                                    for field, value, inline in card.fields
                                ),
                            )
                        suffix = (
                            f":player:{user_id}"
                            if post.card_users
                            else f":card:{index}"
                            if len(post.cards) > 1
                            else ""
                        )
                    else:
                        suffix = f":card:{index}" if len(post.cards) > 1 else ""
                    pending_cards.append((card, identity, tuple(remaining), suffix))
                continue
            await flush_cards()
            if post.grouped:
                name = post.title[:256]
                chunks = []
                value = ""
                for line in (post.value or "Sem resultados").splitlines():
                    while len(line) > 1024:
                        if value:
                            chunks.append(value)
                            value = ""
                        chunks.append(line[:1024])
                        line = line[1024:]
                    if value and len(value) + len(line) + 1 > 1024:
                        chunks.append(value)
                        value = ""
                    value = f"{value}\n{line}" if value else line
                if value:
                    chunks.append(value)
                new_fields = [
                    (name if i == 0 else f"{name[:240]} (continuação)", chunk)
                    for i, chunk in enumerate(chunks)
                ]
                if fields and (
                    channel != group_channel
                    or len(fields) + len(new_fields) > 20
                    or sum(len(n) + len(v) for n, v in fields + new_fields) > 5500
                ):
                    await flush()
                group_channel = channel
                fields.extend(new_fields)
                keys.extend(remaining)
            else:
                await flush()
                await self.send(
                    channel,
                    guild_id,
                    game,
                    remaining,
                    embed(post.value[:4000], title=post.title[:256]),
                )
        await flush_cards()
        await flush()
