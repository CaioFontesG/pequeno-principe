import contextlib

import discord

from pequeno_principe.bot.responses import respond
from pequeno_principe.domain.music_errors import MusicError


class Confirm(discord.ui.View):
    def __init__(self, owner, action):
        super().__init__(timeout=60)
        self.owner, self.action = owner, action
        self.message = None

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(content="⏰ Confirmação expirada", embed=None, view=self)

    @discord.ui.button(label="Confirmar", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Esta confirmação pertence a outra pessoa.", ephemeral=True
            )
        await interaction.response.defer(ephemeral=True)
        self.stop()
        try:
            await self.action(interaction)
        except (ValueError, IndexError, MusicError) as exc:
            await respond(interaction, str(exc) or "Não foi possível concluir a ação.")
        finally:
            await interaction.edit_original_response(view=None)

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Esta confirmação pertence a outra pessoa.", ephemeral=True
            )
        self.stop()
        await interaction.response.edit_message(content="Cancelado.", embed=None, view=None)
