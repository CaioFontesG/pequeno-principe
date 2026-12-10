from pequeno_principe.bot.client import PrinceBot
from pequeno_principe.config import Settings
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.guild_settings import SQLiteGuildSettingsRepository
from pequeno_principe.infra.providers import SystemClock, SystemRandomProvider
from pequeno_principe.infra.sync_repository import SyncRepository
from pequeno_principe.services.guild_settings import GuildSettingsService
from pequeno_principe.services.sync import CommandSyncService


class Container:
    def __init__(self, settings: Settings) -> None:
        self.settings: Settings = settings
        self.database: Database = Database(settings.database_path)
        self.guild_settings: GuildSettingsService = GuildSettingsService(
            SQLiteGuildSettingsRepository(self.database)
        )
        self.command_sync: CommandSyncService = CommandSyncService(SyncRepository(self.database))
        self.clock: SystemClock = SystemClock()
        self.random: SystemRandomProvider = SystemRandomProvider()

    def create_bot(self) -> PrinceBot:
        return PrinceBot(self)
