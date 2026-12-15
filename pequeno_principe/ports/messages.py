from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto
from typing import Protocol

from pequeno_principe.domain.cards import Card


class Delivery(Enum):
    DONE = auto()
    NOT_CONFIGURED = auto()
    PENDING = auto()


class SendStatus(Enum):
    SENT = auto()
    NOT_CONFIGURED = auto()
    UNAVAILABLE = auto()


@dataclass(frozen=True)
class SendResult:
    status: SendStatus
    message_id: int | None = None


@dataclass(frozen=True)
class LedgerEntry:
    nonce: str
    message_id: int | None
    created_at: datetime


class DeliveryLedger(Protocol):
    async def get(self, guild_id: int, channel_key: str, batch_key: str) -> LedgerEntry | None: ...
    async def begin(self, guild_id: int, channel_key: str, batch_key: str, nonce: str) -> None: ...
    async def confirm(
        self, guild_id: int, channel_key: str, batch_key: str, message_id: int
    ) -> None: ...


class MessageSink(Protocol):
    async def send(
        self,
        guild_id: int,
        channel_key: str,
        header: str,
        cards: Sequence[Card],
        nonce: str | None = None,
    ) -> SendResult: ...
    async def find(
        self, guild_id: int, channel_key: str, nonce: str, since: datetime
    ) -> int | None: ...


class CardPresenter(Protocol):
    def identity(self, item) -> str: ...
    def header(self, batch, index: int) -> str: ...
    def card(self, item) -> Card: ...
