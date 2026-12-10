from typing import Protocol

from pequeno_principe.domain.guild_settings import ChannelKind, GuildSettings


class GuildSettingsRepository(Protocol):
    async def get(self, guild_id: int) -> GuildSettings: ...
    async def set_channel(self, guild_id: int, kind: ChannelKind, channel_id: int) -> None: ...
