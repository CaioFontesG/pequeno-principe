import asyncio
import contextlib

from pequeno_principe.bot.achievement_publisher import DiscordAchievementPublisher
from pequeno_principe.bot.auto_betting_publisher import DiscordAutoBetPublisher
from pequeno_principe.bot.clash import DiscordClashPublisher
from pequeno_principe.bot.client import PrinceBot
from pequeno_principe.bot.deals_publisher import DiscordDealsPublisher
from pequeno_principe.bot.game_publisher import DiscordGamePublisher
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.bot.responses import embed
from pequeno_principe.bot.steam_presenter import SteamPresenter
from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.bot.weekly_summary import DiscordWeeklyPublisher
from pequeno_principe.bot.xbox_presenter import XboxPresenter
from pequeno_principe.config import Settings
from pequeno_principe.domain.game_stats import Queue
from pequeno_principe.infra.achievements import SQLiteAchievements
from pequeno_principe.infra.auto_betting import SQLiteAutoBetRepository
from pequeno_principe.infra.betting import SQLiteBettingRepository
from pequeno_principe.infra.birthdays import SQLiteBirthdays
from pequeno_principe.infra.clash import SQLiteClashRepository
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.deals_repository import SQLiteDeals
from pequeno_principe.infra.duel_games import SQLiteGameEscrows
from pequeno_principe.infra.economy import SQLiteEconomyRepository
from pequeno_principe.infra.events import SQLiteEvents
from pequeno_principe.infra.fun_extra import SQLiteFunExtra
from pequeno_principe.infra.game_following import SQLiteGameFollowing
from pequeno_principe.infra.game_names import CommunityDragonNames
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.infra.guide_discord import DiscordGuideTransport
from pequeno_principe.infra.guide_repository import SQLiteGuideRepository
from pequeno_principe.infra.guild_settings import SQLiteGuildSettingsRepository
from pequeno_principe.infra.message_deliveries import SQLiteDeliveryLedger
from pequeno_principe.infra.music_cache_files import MusicCacheFileSystem
from pequeno_principe.infra.music_cache_index import SQLiteMusicCacheIndex
from pequeno_principe.infra.music_discord import DiscordAudioOutput
from pequeno_principe.infra.music_loaders import DownloadTrackLoader, StreamTrackLoader
from pequeno_principe.infra.music_panel import SQLiteMusicPanels
from pequeno_principe.infra.music_radio import YouTubeMixRecommender
from pequeno_principe.infra.music_spotify import SpotifyClient
from pequeno_principe.infra.music_ytdlp import YTDLPResolver
from pequeno_principe.infra.openxbl import OpenXblProvider
from pequeno_principe.infra.openxbl_deals import OpenXblDeals
from pequeno_principe.infra.play_together import SQLiteInviteCooldowns
from pequeno_principe.infra.providers import SystemClock, SystemRandomProvider
from pequeno_principe.infra.quotes import SQLiteQuotes
from pequeno_principe.infra.rank_emblems import ConfiguredRankEmblems
from pequeno_principe.infra.reminders import SQLiteReminders
from pequeno_principe.infra.request_budget import Priority, RequestBudget
from pequeno_principe.infra.rewards import SQLiteRewardRepository
from pequeno_principe.infra.riot import TftRiotSource
from pequeno_principe.infra.riot_assets import DataDragonAssets, TftDataDragonAssets
from pequeno_principe.infra.riot_lol import RiotApiLolProvider
from pequeno_principe.infra.shop import SQLiteShopRepository
from pequeno_principe.infra.shop_discord import DiscordNicknameManager, DiscordRoleManager
from pequeno_principe.infra.stats import SQLiteStats
from pequeno_principe.infra.steam import SteamWebApiProvider
from pequeno_principe.infra.steam_achievements import SteamAchievementProvider
from pequeno_principe.infra.steam_store import SteamStoreDeals
from pequeno_principe.infra.store_covers import XboxStoreCovers
from pequeno_principe.infra.sync_repository import SyncRepository
from pequeno_principe.infra.trivia import SQLiteTrivia
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.infra.wallet import SQLiteWalletRepository
from pequeno_principe.infra.weekly_summary import SQLiteWeeklyRepository
from pequeno_principe.infra.word_games import SQLiteWordRewards
from pequeno_principe.infra.word_lists import load_words
from pequeno_principe.services.achievement_collector import AchievementCollector
from pequeno_principe.services.achievement_cycle import AchievementCycle
from pequeno_principe.services.achievement_links import AchievementLinks
from pequeno_principe.services.achievement_poller import AchievementPoller
from pequeno_principe.services.achievement_queries import AchievementQueries
from pequeno_principe.services.auto_betting import AutoBetService
from pequeno_principe.services.auto_betting_poller import AutoBetPoller
from pequeno_principe.services.betting import BettingService
from pequeno_principe.services.birthdays import BirthdayService
from pequeno_principe.services.channel_games import ChannelGames
from pequeno_principe.services.clash import ClashPoller
from pequeno_principe.services.deals import DealsService
from pequeno_principe.services.duel_games import DuelGames
from pequeno_principe.services.economy import EconomyService
from pequeno_principe.services.events import EventService
from pequeno_principe.services.fun import FunService
from pequeno_principe.services.fun_extra import FunExtraService
from pequeno_principe.services.game_events import (
    LolMatchSummarizer,
    SnapshotEventEngine,
    TftMatchSummarizer,
)
from pequeno_principe.services.game_following import GameFollowingService
from pequeno_principe.services.game_pass_digest import GamePassDigest
from pequeno_principe.services.game_poller import GamePoller
from pequeno_principe.services.game_profile import GameProfileService
from pequeno_principe.services.game_rewards import GameRewardPublisher
from pequeno_principe.services.game_stats import (
    GameChannelService,
    GameLinkService,
    ServerRankingService,
)
from pequeno_principe.services.guide import GuideService
from pequeno_principe.services.guild_settings import GuildSettingsService
from pequeno_principe.services.image_resolver import FallbackImageResolver
from pequeno_principe.services.image_sources import (
    AchievementIconSource,
    RememberedTitleImageSource,
    TitleCoverSource,
)
from pequeno_principe.services.lol_collectors import ChallengeCollector, MasteryCollector
from pequeno_principe.services.lol_profile import LolProfileService
from pequeno_principe.services.lol_queries import LolQueries
from pequeno_principe.services.music_cache import MusicCacheManager
from pequeno_principe.services.music_player import MusicPlayerService
from pequeno_principe.services.music_resolver import MusicResolver
from pequeno_principe.services.play_together import PlayTogetherService
from pequeno_principe.services.polling_schedules import (
    AdaptiveBudgetSchedule,
    FixedIntervalSchedule,
)
from pequeno_principe.services.reminders import ReminderService
from pequeno_principe.services.rewards import RewardService
from pequeno_principe.services.riot_link import RiotGameStrategy, RiotLinkService
from pequeno_principe.services.scheduler import Scheduler
from pequeno_principe.services.shop import ShopService
from pequeno_principe.services.stats import StatsService
from pequeno_principe.services.sync import CommandSyncService
from pequeno_principe.services.trivia import TriviaService
from pequeno_principe.services.wallet import WalletService
from pequeno_principe.services.weekly_summary import RecordingPublisher, WeeklySummary
from pequeno_principe.services.word_games import WordGames


class Container:
    def __init__(self, settings: Settings) -> None:
        self.settings: Settings = settings
        self.database: Database = Database(settings.database_path)
        self.delivery_ledger = SQLiteDeliveryLedger(self.database)
        self._assemble_game_sources()
        self._assemble_game_services()
        self._assemble_core_services()
        self._assemble_achievements()
        self._assemble_social_and_deals()
        self._assemble_music()

    def _assemble_game_sources(self) -> None:
        settings = self.settings
        self.game_stats_repository = SQLiteGameStats(self.database)
        self.game_channels = GameChannelService(self.game_stats_repository)
        self.game_names = CommunityDragonNames(settings.database_path.parent / "game_names")
        self.rank_emblems = ConfiguredRankEmblems(
            {
                ("lol", tier): (
                    "https://raw.communitydragon.org/latest/plugins/rcp-fe-lol-static-assets/"
                    f"global/default/images/ranked-emblem/emblem-{tier.lower()}.png"
                )
                for tier in (
                    "IRON",
                    "BRONZE",
                    "SILVER",
                    "GOLD",
                    "PLATINUM",
                    "EMERALD",
                    "DIAMOND",
                    "MASTER",
                    "GRANDMASTER",
                    "CHALLENGER",
                )
            }
        )
        self.game_assets = DataDragonAssets()
        self.tft_assets = TftDataDragonAssets()
        self.tft_source = TftRiotSource(settings.riot_api_key) if settings.riot_api_key else None
        self.lol_source = (
            RiotApiLolProvider(settings.riot_lol_api_key) if settings.riot_lol_api_key else None
        )
        self.xbox_budget = RequestBudget()
        self.xbox_source = (
            OpenXblProvider(settings.openxbl_api_key, self.xbox_budget)
            if settings.openxbl_api_key
            else None
        )
        self.steam_source = (
            SteamWebApiProvider(settings.steam_api_key) if settings.steam_api_key else None
        )
        self.steam_provider = (
            SteamAchievementProvider(self.steam_source) if self.steam_source else None
        )
        enabled_games = ()
        if self.tft_source:
            enabled_games += (("tft", "tft", "♟️・tft"),)
        if self.lol_source:
            enabled_games += (("lol", "lol", "⚔️・lol"),)
        if self.xbox_source:
            enabled_games += (("xbox", "xbox", "🎮・xbox"),)
        self.game_channel_specs = (
            (("achievements", "conquistas", "🏆・conquistas"), *enabled_games)
            if enabled_games or self.steam_source
            else ()
        )
        if self.xbox_source or self.steam_source:
            self.game_channel_specs += (("deals", "promocoes", "🏷️・promocoes"),)

    def _assemble_game_services(self) -> None:
        self.tft_links = (
            GameLinkService(self.tft_source, self.game_stats_repository, "tft")
            if self.tft_source
            else None
        )
        self.tft_profile = (
            GameProfileService(
                self.game_stats_repository,
                self.tft_source,
                TtlCache(60, 128),
                names=self.game_names,
            )
            if self.tft_source
            else None
        )
        self.tft_ranking = ServerRankingService(self.game_stats_repository, "tft", Queue.RANKED_TFT)
        self.lol_links = (
            GameLinkService(self.lol_source, self.game_stats_repository, "lol")
            if self.lol_source
            else None
        )
        self.lol_profile = (
            LolProfileService(self.game_stats_repository, self.lol_source, TtlCache(60, 128))
            if self.lol_source
            else None
        )
        self.lol_queries = (
            LolQueries(
                self.game_stats_repository, self.lol_source, self.lol_source, TtlCache(30, 256)
            )
            if self.lol_source
            else None
        )
        self.lol_ranking = ServerRankingService(
            self.game_stats_repository, "lol", Queue.RANKED_SOLO_5x5
        )

        def invalidate_lol(guild_id, user_id):
            if self.lol_profile:
                self.lol_profile.invalidate(guild_id, user_id)
            if self.lol_queries:
                self.lol_queries.invalidate(guild_id, user_id)

        self.riot_links = RiotLinkService(
            self.game_stats_repository,
            (
                RiotGameStrategy("tft", self.tft_links),
                RiotGameStrategy("lol", self.lol_links, invalidate_lol, supports_zoeira=True),
            ),
        )

    def _assemble_core_services(self) -> None:
        settings = self.settings
        self.guide = GuideService(SQLiteGuideRepository(self.database))
        self.wallet = WalletService(SQLiteWalletRepository(self.database))
        self.betting = BettingService(SQLiteBettingRepository(self.database))
        self.economy = EconomyService(SQLiteEconomyRepository(self.database), settings.timezone)
        self.stats = StatsService(SQLiteStats(self.database), settings.timezone)
        self.music_panels = SQLiteMusicPanels(self.database)
        self.guild_settings: GuildSettingsService = GuildSettingsService(
            SQLiteGuildSettingsRepository(self.database)
        )
        self.command_sync: CommandSyncService = CommandSyncService(SyncRepository(self.database))
        self.clock: SystemClock = SystemClock()
        self.rewards = RewardService(
            SQLiteRewardRepository(self.database), self.clock, settings.timezone
        )
        self.play_together = PlayTogetherService(SQLiteInviteCooldowns(self.database), self.clock)

    def _assemble_achievements(self) -> None:
        def images(repository, platform):
            return FallbackImageResolver(
                [
                    AchievementIconSource(),
                    TitleCoverSource(),
                    RememberedTitleImageSource(repository, platform),
                ]
            )

        self.xbox_repository = SQLiteAchievements(self.database) if self.xbox_source else None
        self.xbox_collector = (
            AchievementCollector(
                self.xbox_source,
                self.xbox_repository,
                self.clock,
                images=images(self.xbox_repository, "xbox"),
            )
            if self.xbox_source
            else None
        )
        self.xbox_links = (
            AchievementLinks(
                self.xbox_source, self.xbox_repository, self.xbox_collector, self.clock
            )
            if self.xbox_source
            else None
        )
        self.xbox_queries = (
            AchievementQueries(
                "xbox",
                self.xbox_source,
                self.xbox_repository,
                TtlCache(600, 128),
                TtlCache(60, 128),
                TtlCache(600, 128),
            )
            if self.xbox_source
            else None
        )
        self.steam_repository = SQLiteAchievements(self.database) if self.steam_provider else None
        self.steam_collector = (
            AchievementCollector(
                self.steam_provider,
                self.steam_repository,
                self.clock,
                milestones=(),
                empty_history_is_private=False,
                track_score=True,
                images=images(self.steam_repository, "steam"),
            )
            if self.steam_provider
            else None
        )
        self.steam_links = (
            AchievementLinks(
                self.steam_provider, self.steam_repository, self.steam_collector, self.clock
            )
            if self.steam_provider
            else None
        )
        self.steam_queries = (
            AchievementQueries(
                "steam",
                self.steam_provider,
                self.steam_repository,
                TtlCache(600, 128),
                TtlCache(60, 128),
                TtlCache(600, 128),
            )
            if self.steam_provider
            else None
        )

    def _assemble_social_and_deals(self) -> None:
        settings = self.settings
        self.reminders = ReminderService(SQLiteReminders(self.database), self.clock)
        self.game_following = GameFollowingService(SQLiteGameFollowing(self.database), self.clock)
        self.deals = (
            DealsService(
                [SteamStoreDeals()]
                + ([OpenXblDeals(self.xbox_source)] if self.xbox_source else []),
                SQLiteDeals(self.database),
                self.game_following,
                self.clock,
            )
            if self.xbox_source or self.steam_source
            else None
        )
        self.events = EventService(SQLiteEvents(self.database), self.clock, settings.timezone)
        self.birthdays = BirthdayService(
            SQLiteBirthdays(self.database), self.clock, settings.timezone
        )
        self.random: SystemRandomProvider = SystemRandomProvider()
        self.duel_games = DuelGames(SQLiteGameEscrows(self.database), self.random)
        self.channel_games = ChannelGames()
        self.trivia = TriviaService(
            SQLiteTrivia(self.database), self.channel_games, self.clock, settings.timezone
        )
        self.word_games = WordGames(
            self.channel_games,
            SQLiteWordRewards(self.database),
            load_words(),
            self.clock,
            settings.timezone,
            self.random,
        )
        self.fun = FunService(SQLiteQuotes(self.database), self.random)
        self.fun_extra = FunExtraService(
            SQLiteFunExtra(self.database), settings.timezone, self.clock, self.random
        )

    def _assemble_music(self) -> None:
        settings = self.settings
        self.music_index = SQLiteMusicCacheIndex(self.database)
        self.music_files = MusicCacheFileSystem(settings.music_cache_dir)
        self.music_cache = MusicCacheManager(
            self.music_index,
            self.music_files,
            self.clock,
            ttl_days=settings.music_cache_ttl,
            max_bytes=int(settings.music_cache_max_gb * 1024**3),
            min_free_bytes=int(settings.music_cache_min_free_gb * 1024**3),
        )
        self.spotify = SpotifyClient()
        self.ytdlp = YTDLPResolver(
            playlist_limit=settings.music_playlist_limit,
            max_track_minutes=settings.music_max_track_minutes,
            cookies=settings.ytdlp_cookies,
        )
        self.music_resolver = MusicResolver(self.ytdlp, self.spotify)
        self.radio_recommender = YouTubeMixRecommender(self.ytdlp)
        self.radio_preferences = SQLiteGuildSettingsRepository(self.database)
        self.music_stream = StreamTrackLoader(self.music_resolver)
        self.music_loader = (
            DownloadTrackLoader(self.music_cache, self.music_stream, cookies=settings.ytdlp_cookies)
            if settings.music_mode == "download"
            else self.music_stream
        )

    def create_bot(self) -> PrinceBot:
        bot = PrinceBot(self)
        weekly_repository = SQLiteWeeklyRepository(self.database)
        self._assemble_game_pollers(bot, weekly_repository)
        self._assemble_achievement_pollers(bot)
        self._assemble_remaining_pollers(bot, weekly_repository)
        self._assemble_shop(bot)
        return bot

    def _assemble_game_pollers(self, bot, weekly_repository) -> None:
        if self.tft_source:
            queues = (Queue.RANKED_TFT, Queue.RANKED_TFT_DOUBLE_UP, Queue.RANKED_TFT_TURBO)
            self.game_poller = GamePoller(
                "tft",
                queues,
                self.tft_source,
                self.tft_source,
                self.game_stats_repository,
                SnapshotEventEngine("tft", queues, TftMatchSummarizer(self.game_names)),
                RecordingPublisher(
                    weekly_repository,
                    GameRewardPublisher(
                        DiscordGamePublisher(
                            bot,
                            self.game_stats_repository,
                            TftPresenter(
                                self.game_names,
                                assets=self.tft_assets,
                                rank_emblems=self.rank_emblems,
                            ),
                            self.delivery_ledger,
                        ),
                        self.rewards,
                    ),
                    self.clock,
                ),
            )
        else:
            self.game_poller = None
        if self.lol_source:
            queues = (Queue.RANKED_SOLO_5x5, Queue.RANKED_FLEX_SR)
            self.lol_poller = GamePoller(
                "lol",
                queues,
                self.lol_source,
                self.lol_source,
                self.game_stats_repository,
                SnapshotEventEngine("lol", queues, LolMatchSummarizer()),
                RecordingPublisher(
                    weekly_repository,
                    GameRewardPublisher(
                        DiscordGamePublisher(
                            bot,
                            self.game_stats_repository,
                            LolPresenter(
                                self.game_names,
                                assets=self.game_assets,
                                rank_emblems=self.rank_emblems,
                            ),
                            self.delivery_ledger,
                        ),
                        self.rewards,
                    ),
                    self.clock,
                ),
                collectors=(ChallengeCollector(self.lol_source), MasteryCollector(self.lol_source)),
            )
        else:
            self.lol_poller = None

    def _assemble_achievement_pollers(self, bot) -> None:
        xbox_schedules = {
            "adaptive": lambda: AdaptiveBudgetSchedule(
                lambda: self.xbox_budget.remaining(Priority.ACHIEVEMENTS)
            ),
        }
        steam_schedules = {
            "fixed": lambda: FixedIntervalSchedule(self.settings.steam_poll_seconds),
        }
        self.xbox_poller = None
        if self.xbox_source:
            publisher = DiscordAchievementPublisher(
                bot, self.game_channels, XboxPresenter(), ledger=self.delivery_ledger
            )
            cycle = AchievementCycle(
                "xbox",
                self.xbox_source,
                self.xbox_repository,
                self.xbox_collector,
                self.play_together,
                publisher,
                self.clock,
                rewards=self.rewards,
                schedule=xbox_schedules[self.settings.xbox_poll_strategy](),
            )
            digest = GamePassDigest("xbox", self.xbox_source, self.xbox_repository, self.clock)
            self.xbox_poller = AchievementPoller(cycle, digest, publisher)
        self.steam_poller = None
        if self.steam_provider:
            publisher = DiscordAchievementPublisher(
                bot, self.game_channels, SteamPresenter(), ledger=self.delivery_ledger
            )
            cycle = AchievementCycle(
                "steam",
                self.steam_provider,
                self.steam_repository,
                self.steam_collector,
                self.play_together,
                publisher,
                self.clock,
                rewards=self.rewards,
                schedule=steam_schedules[self.settings.steam_poll_strategy](),
            )
            self.steam_poller = AchievementPoller(cycle)

    def _assemble_remaining_pollers(self, bot, weekly_repository) -> None:
        auto_repo = SQLiteAutoBetRepository(self.database)
        auto_publisher = DiscordAutoBetPublisher(bot, self.betting)
        auto_pollers = tuple(
            AutoBetPoller(
                game,
                self.game_stats_repository,
                source,
                AutoBetService(auto_repo, self.betting, self.game_stats_repository, source),
                auto_publisher,
            )
            for game, source in (("lol", self.lol_source), ("tft", self.tft_source))
            if source
        )
        weekly = WeeklySummary(
            weekly_repository, DiscordWeeklyPublisher(bot, self.game_channels), self.clock
        )
        deals_pollers = ()
        if self.deals:
            deals_publisher = DiscordDealsPublisher(
                bot,
                self.game_channels,
                self.game_following,
                ledger=self.delivery_ledger,
                covers=XboxStoreCovers(),
            )

            async def run_deals():
                await self.deals.run(deals_publisher)

            deals_pollers = (Scheduler(self.clock, self.deals.next_due, run_deals),)
        self.pollers = (
            (
                (weekly,)
                if any((self.tft_source, self.lol_source, self.xbox_source, self.steam_provider))
                else ()
            )
            + (
                (
                    ClashPoller(
                        self.lol_source,
                        self.game_stats_repository,
                        SQLiteClashRepository(self.database),
                        DiscordClashPublisher(bot, self.game_channels),
                        self.clock,
                    ),
                )
                if self.lol_source
                else ()
            )
            + auto_pollers
            + deals_pollers
            + tuple(
                poller
                for poller in (
                    self.game_poller,
                    self.lol_poller,
                    self.xbox_poller,
                    self.steam_poller,
                )
                if poller
            )
        )

    def _assemble_shop(self, bot) -> None:
        self.shop = ShopService(
            SQLiteShopRepository(self.database),
            self.wallet,
            DiscordRoleManager(bot),
            DiscordNicknameManager(bot),
            self.clock,
        )

    async def open_resources(self):
        await self.database.open()
        await self.database.migrate()
        await self.duel_games.escrows.recover()
        await self.music_cache.reconcile()
        return asyncio.create_task(self.music_cache.run_cleanup())

    async def stop_music_cleanup(self, task):
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def close_resources(self):
        if self.xbox_source:
            await self.xbox_source.close()
        await self.database.close()

    def create_music_player(self, listener):
        return MusicPlayerService(
            self.music_loader,
            self.music_cache,
            self.clock,
            self.random,
            listener,
            recommender=self.radio_recommender,
            radio_preferences=self.radio_preferences,
            max_radio_duration=self.ytdlp.max_duration,
        )

    def create_audio_output(self, voice):
        return DiscordAudioOutput(voice)

    def create_guide_transport(self, guild):
        return DiscordGuideTransport(guild, embed)
