from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class ShopRequest:
    guild_id: int
    user_id: int
    kind: str
    value: str
    role_id: int | None = None
    target_id: int | None = None


class RoleManager(Protocol):
    async def check(self, request: ShopRequest) -> None: ...
    async def apply(self, request: ShopRequest) -> tuple[int, bool]: ...


class ShopRepository(Protocol):
    async def get_role(self, guild_id: int, user_id: int, kind: str) -> int | None: ...
    async def save_role(self, guild_id: int, user_id: int, kind: str, role_id: int) -> None: ...


class ShopEffect(Protocol):
    async def check(self, request: ShopRequest) -> None: ...
    async def apply(self, request: ShopRequest) -> tuple[int, bool]: ...


@dataclass(frozen=True)
class TemporaryNickname:
    guild_id: int
    user_id: int
    previous_nick: str | None
    new_nick: str
    expires_at: datetime
    retries: int = 0


class NicknameManager(Protocol):
    async def check(self, guild_id: int, user_id: int) -> str | None: ...
    async def apply(self, guild_id: int, user_id: int, nickname: str | None) -> None: ...
    async def restore(self, record: TemporaryNickname) -> None: ...


class NicknameUnavailable(Exception):
    """The member is gone or the bot cannot restore their nickname permanently."""


class NicknameRepository(Protocol):
    async def add_nickname(self, record: TemporaryNickname) -> None: ...
    async def delete_nickname(self, guild_id: int, user_id: int) -> None: ...
    async def next_nickname(self) -> TemporaryNickname | None: ...
    async def retry_nickname(self, record: TemporaryNickname, when: datetime) -> None: ...
