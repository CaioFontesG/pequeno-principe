from pequeno_principe.domain.guild_settings import ChannelKind, GuildSettings
from pequeno_principe.infra.database import Database


class SQLiteGuildSettingsRepository:
    def __init__(self, database: Database):
        self.database = database

    async def get_radio_enabled(self, guild_id: int) -> bool:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT radio_enabled FROM guild_settings WHERE guild_id = ?", (guild_id,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return bool(row[0]) if row else False

    async def set_radio_enabled(self, guild_id: int, enabled: bool) -> None:
        async with self.database.transaction() as db:
            await db.execute(
                "INSERT INTO guild_settings (guild_id, radio_enabled) VALUES (?, ?) "
                "ON CONFLICT(guild_id) DO UPDATE SET radio_enabled = excluded.radio_enabled",
                (guild_id, int(enabled)),
            )

    async def get(self, guild_id: int) -> GuildSettings:
        async with (
            self.database.connection() as db,
            db.execute(
                "SELECT quotes_channel_id, welcome_channel_id, announcements_channel_id "
                "FROM guild_settings WHERE guild_id = ?",
                (guild_id,),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return GuildSettings(guild_id, *row) if row else GuildSettings(guild_id)

    async def set_channel(self, guild_id: int, kind: ChannelKind, channel_id: int) -> None:
        if not isinstance(kind, ChannelKind):
            raise ValueError("Tipo inválido")
        column = kind.column
        async with self.database.transaction() as db:
            await db.execute(
                f"INSERT INTO guild_settings (guild_id, {column}) VALUES (?, ?) "
                f"ON CONFLICT(guild_id) DO UPDATE SET {column} = excluded.{column}",
                (guild_id, channel_id),
            )
