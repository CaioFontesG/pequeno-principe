class BatchPublisher:
    def __init__(self, sink, size=10):
        if size <= 0:
            raise ValueError("size must be positive")
        self.sink, self.size = sink, min(size, 10)

    async def publish(self, guild_id, channel_key, items, presenter, delivered):
        batch, cards = [], []
        total = grouped_index = sent_count = 0

        async def send_batch(batch, cards, header):
            sent = await self.sink.send(guild_id, channel_key, header, cards)
            if sent:
                await delivered(batch)
            return sent

        for item in items:
            card = presenter.card(item)
            if batch and (card.standalone or len(cards) == self.size or total + card.size > 6000):
                if not await send_batch(batch, cards, presenter.header(batch, grouped_index)):
                    return sent_count > 0
                sent_count += 1
                grouped_index += 1
                batch, cards, total = [], [], 0
            if card.standalone:
                if not await send_batch([item], [card], card.content):
                    return sent_count > 0
                sent_count += 1
            else:
                batch.append(item)
                cards.append(card)
                total += card.size
        if batch and not await send_batch(batch, cards, presenter.header(batch, grouped_index)):
            return sent_count > 0
        return True
