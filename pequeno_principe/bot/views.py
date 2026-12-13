import contextlib

import discord


class PaginatedView(discord.ui.View):
    def update_page_buttons(self, first, last):
        self.previous.disabled = first
        self.next_page.disabled = last

    async def check_owner(self, interaction, owner, refusal):
        if interaction.user.id == owner:
            return True
        await interaction.response.send_message(refusal, ephemeral=True)
        return False


class ExpiringConfirmationView(discord.ui.View):
    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(content="⏰ Confirmação expirada", embed=None, view=self)
