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
from pequeno_principe.bot.responses import notice_card, respond_card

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
        self._poller_tasks = []
        self.tree.on_error = self.on_tree_error

    async def setup_hook(self):
        self._music_cleanup_task = await self.container.open_resources()
        for feature in pkgutil.iter_modules(features.__path__, features.__name__ + "."):
            await importlib.import_module(feature.name).setup(self, self.container)
        self._poller_tasks = [
            asyncio.create_task(self._run_poller(poller)) for poller in self.container.pollers
        ]

    async def _run_poller(self, poller):
        try:
            await self.wait_until_ready()
        except RuntimeError:
            logger.warning("Cliente não inicializado; loop não iniciado.")
            return
        await poller.run()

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
        if getattr(error, "music_handled", False):
            return
        logger.error("Erro em comando", exc_info=(type(error), error, error.__traceback__))
        if isinstance(error, app_commands.MissingPermissions):
            message = "Você não tem permissão para usar esse comando."
            title, warning = "Permissão necessária", True
        elif isinstance(error, app_commands.BotMissingPermissions):
            message = "Não tenho as permissões necessárias para fazer isso."
            title, warning = "Permissão necessária", True
        elif isinstance(error, app_commands.CommandOnCooldown):
            message = f"Calma! Tente novamente em {error.retry_after:.0f} segundos."
            title, warning = "Aguarde um pouco", True
        else:
            message = "Ops, não consegui executar esse comando. Tente novamente."
            title, warning = "Não consegui concluir o comando", False
        await respond_card(interaction, notice_card(message, title=title, warning=warning))

    async def close(self):
        try:
            for task in self._poller_tasks:
                task.cancel()
            for task in self._poller_tasks:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            await self.container.stop_music_cleanup(self._music_cleanup_task)
            await super().close()
        finally:
            await self.container.close_resources()
