from collections.abc import Sequence
from typing import Protocol

from pequeno_principe.domain.cards import Card


class MessageSink(Protocol):
    async def send(
        self, guild_id: int, channel_key: str, header: str, cards: Sequence[Card]
    ) -> bool: ...


class CardPresenter(Protocol):
    def header(self, batch, index: int) -> str: ...
    def card(self, item) -> Card: ...
