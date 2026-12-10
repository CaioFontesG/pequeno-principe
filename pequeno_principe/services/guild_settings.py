from pequeno_principe.domain.guild_settings import ChannelKind, GuildSettings
from pequeno_principe.ports.guild_settings import GuildSettingsRepository


class GuildSettingsService:
    def __init__(self, repository: GuildSettingsRepository):
        self.repository = repository

    async def get(self, guild_id: int) -> GuildSettings:
        return await self.repository.get(guild_id)

    async def set_channel(self, guild_id: int, kind: ChannelKind, channel_id: int) -> None:
        if not isinstance(kind, ChannelKind) or channel_id <= 0:
            raise ValueError("Canal ou tipo inválido.")
        await self.repository.set_channel(guild_id, kind, channel_id)
