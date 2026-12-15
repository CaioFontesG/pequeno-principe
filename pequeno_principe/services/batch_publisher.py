from pequeno_principe.services.batching import chunked


class BatchPublisher:
    def __init__(self, sink, size=10):
        self.sink, self.size = sink, size

    async def publish(self, guild_id, channel_key, items, presenter, delivered):
        for index, batch in enumerate(chunked(items, self.size)):
            sent = await self.sink.send(
                guild_id,
                channel_key,
                presenter.header(batch, index),
                [presenter.card(item) for item in batch],
            )
            if not sent:
                return index > 0
            await delivered(batch)
        return True
