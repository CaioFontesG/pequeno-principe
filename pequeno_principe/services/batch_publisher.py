import hashlib

from pequeno_principe.domain.cards import (
    MAX_EMBEDS,
    MAX_MESSAGE_SIZE,
    NONCE_RESERVE,
    validate_cards,
)
from pequeno_principe.ports.messages import Delivery, SendStatus


class BatchPublisher:
    def __init__(self, sink, size=10, ledger=None):
        if size <= 0:
            raise ValueError("size must be positive")
        self.sink, self.size = sink, min(size, MAX_EMBEDS)
        self.ledger = ledger

    async def publish(self, guild_id, channel_key, items, presenter, delivered):
        batch, cards = [], []
        total = grouped_index = sent_count = 0
        limit = (
            MAX_MESSAGE_SIZE - NONCE_RESERVE
            if self.ledger is not None and callable(getattr(presenter, "identity", None))
            else MAX_MESSAGE_SIZE
        )

        async def send_batch(batch, cards, header):
            validate_cards(cards, nonce=limit != MAX_MESSAGE_SIZE)
            nonce = batch_key = None
            if self.ledger is not None and callable(getattr(presenter, "identity", None)):
                identities = sorted(presenter.identity(item) for item in batch)
                payload = "|".join([str(guild_id), channel_key, *identities])
                batch_key = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                nonce = batch_key[:25]
                entry = await self.ledger.get(guild_id, channel_key, batch_key)
                if entry:
                    nonce = entry.nonce
                    message_id = entry.message_id
                    if message_id is None:
                        message_id = await self.sink.find(
                            guild_id, channel_key, nonce, entry.created_at
                        )
                        if message_id is not None:
                            await self.ledger.confirm(guild_id, channel_key, batch_key, message_id)
                    if message_id is not None:
                        await delivered(batch)
                        return SendStatus.SENT
                else:
                    await self.ledger.begin(guild_id, channel_key, batch_key, nonce)
            if nonce is None:
                result = await self.sink.send(guild_id, channel_key, header, cards)
            else:
                result = await self.sink.send(guild_id, channel_key, header, cards, nonce=nonce)
            if result.status is SendStatus.SENT:
                if self.ledger is not None and batch_key is not None:
                    await self.ledger.confirm(guild_id, channel_key, batch_key, result.message_id)
                await delivered(batch)
            return result.status

        def outcome(status):
            if status is SendStatus.NOT_CONFIGURED and not sent_count:
                return Delivery.NOT_CONFIGURED
            return Delivery.PENDING

        for item in items:
            card = presenter.card(item)
            if batch and (
                card.standalone
                or sum(c.embed_count for c in cards) + card.embed_count > self.size
                or total + card.size > limit
            ):
                status = await send_batch(batch, cards, presenter.header(batch, grouped_index))
                if status is not SendStatus.SENT:
                    return outcome(status)
                sent_count += 1
                grouped_index += 1
                batch, cards, total = [], [], 0
            if card.standalone:
                status = await send_batch([item], [card], card.content)
                if status is not SendStatus.SENT:
                    return outcome(status)
                sent_count += 1
            else:
                batch.append(item)
                cards.append(card)
                total += card.size
        if batch:
            status = await send_batch(batch, cards, presenter.header(batch, grouped_index))
            if status is not SendStatus.SENT:
                return outcome(status)
        return Delivery.DONE
