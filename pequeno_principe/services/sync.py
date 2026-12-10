import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

from pequeno_principe.ports.sync import CommandSyncRepository


class CommandSyncService:
    def __init__(self, repository: CommandSyncRepository):
        self.repository = repository

    async def sync(
        self,
        guild_id: int,
        application_id: int,
        payload: list[dict[str, Any]],
        sync_callback: Callable[[], Awaitable[object]],
        *,
        force: bool = False,
    ) -> bool:
        data = {
            "application_id": application_id,
            "commands": sorted(payload, key=lambda x: (x.get("type", 1), x["name"])),
        }
        digest = hashlib.sha256(
            json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        if not force and await self.repository.get(guild_id) == digest:
            return False
        await sync_callback()
        await self.repository.set(guild_id, digest)
        return True

    async def forget(self, guild_id: int) -> None:
        await self.repository.delete(guild_id)
