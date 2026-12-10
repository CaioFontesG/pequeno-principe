from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ShopRequest:
    guild_id: int
    user_id: int
    kind: str
    value: str
    role_id: int | None = None


class RoleManager(Protocol):
    async def check(self, request: ShopRequest) -> None: ...
    async def apply(self, request: ShopRequest) -> tuple[int, bool]: ...


class ShopRepository(Protocol):
    async def get_role(self, guild_id: int, user_id: int, kind: str) -> int | None: ...
    async def save_role(self, guild_id: int, user_id: int, kind: str, role_id: int) -> None: ...


class ShopEffect(Protocol):
    async def check(self, request: ShopRequest) -> None: ...
    async def apply(self, request: ShopRequest) -> tuple[int, bool]: ...
