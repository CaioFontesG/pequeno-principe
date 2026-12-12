import asyncio
import contextlib
import importlib
import logging
import pkgutil
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot import features
from pequeno_principe.bot.responses import respond

if TYPE_CHECKING:
    from pequeno_principe.container import Container

logger = logging.getLogger(__name__)


class PrinceBot(commands.Bot):
    def __init__(self, container: Container):
        intents = discord.Intents.default()
        intents.message_content = intents.members = intents.voice_states = True
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.container = container
        self._ready_synced = False
        self._music_cleanup_task = None
        self._game_poller_task = None
        self._lol_poller_task = None
        self.tree.on_error = self.on_tree_error

    async def setup_hook(self):
        await self.container.database.open()
        await self.container.database.migrate()
        await self.container.duel_games.escrows.recover()
        await self.container.music_cache.reconcile()
        self._music_cleanup_task = asyncio.create_task(self.container.music_cache.run_cleanup())
        for feature in pkgutil.iter_modules(features.__path__, features.__name__ + "."):
            await importlib.import_module(feature.name).setup(self, self.container)
        if self.container.game_poller:
            self._game_poller_task = asyncio.create_task(self._run_game_poller())
        if getattr(self.container, "lol_poller", None):
            self._lol_poller_task = asyncio.create_task(self._run_lol_poller())

    async def _run_lol_poller(self):
        await self.wait_until_ready()
        await self.container.lol_poller.run()

    async def _run_game_poller(self):
        await self.wait_until_ready()
        await self.container.game_poller.run()

    async def sync_guild(self, guild, *, force=False):
        try:
            self.tree.copy_global_to(guild=guild)
            payload = [
                command.to_dict(self.tree) for command in self.tree.get_commands(guild=guild)
            ]
            await self.container.command_sync.sync(
                guild.id,
                self.application_id,
                payload,
                lambda: self.tree.sync(guild=guild),
                force=force,
            )
            guide = self.get_cog("Guide")
            if guide:
                guide.command_ids.pop(guild.id, None)
        except Exception:
            logger.exception("Não foi possível sincronizar os comandos do servidor %s", guild.id)

    async def on_ready(self):
        if not self._ready_synced:
            self._ready_synced = True
            for guild in self.guilds:
                await self.sync_guild(guild)

    async def on_guild_join(self, guild):
        await self.sync_guild(guild, force=True)

    async def on_guild_remove(self, guild):
        await self.container.command_sync.forget(guild.id)

    async def on_tree_error(self, interaction, error):
        logger.error("Erro em comando", exc_info=(type(error), error, error.__traceback__))
        if isinstance(error, app_commands.MissingPermissions):
            message = "Você não tem permissão para usar esse comando."
        elif isinstance(error, app_commands.BotMissingPermissions):
            message = "Não tenho as permissões necessárias para fazer isso."
        elif isinstance(error, app_commands.CommandOnCooldown):
            message = f"Calma! Tente novamente em {error.retry_after:.0f} segundos."
        else:
            message = "Ops, não consegui executar esse comando. Tente novamente."
        await respond(interaction, message)

    async def close(self):
        try:
            if self._lol_poller_task:
                self._lol_poller_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._lol_poller_task
            if self._game_poller_task:
                self._game_poller_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._game_poller_task
            if self._music_cleanup_task:
                self._music_cleanup_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._music_cleanup_task
            await super().close()
        finally:
            await self.container.database.close()
