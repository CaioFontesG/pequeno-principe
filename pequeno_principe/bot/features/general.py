import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.guide_content import (
    GAME_AUTOMATION_HELP,
    RARITY_HELP,
    is_admin,
    required_permissions,
)
from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.bot.views import PaginatedView


def help_pages(command_list, permissions):
    categories = {}
    administrator = bool(permissions & discord.Permissions(administrator=True).value)

    def walk(command, prefix="", category="Geral", inherited=0):
        required = inherited | required_permissions(command)
        if required and not administrator and (permissions & required) != required:
            return
        name = f"{prefix} {command.name}".strip()
        if isinstance(command, app_commands.Group):
            for child in command.commands:
                walk(child, name, command.name if not prefix else category, required)
        else:
            admin = is_admin(command)
            if admin and not required and not administrator:
                return
            section = "Administração" if admin else category
            categories.setdefault(section, []).append(f"`/{name}` — {command.description}")

    for command in command_list:
        walk(command)
    pages = []
    for category, lines in categories.items():
        page = ""
        for line in lines:
            if len(page) + len(line) + 1 > 4000:
                pages.append(embed(page, title=category[:256]))
                page = ""
            page += line + "\n"
        if page:
            pages.append(embed(page, title=category[:256]))
    pages.append(embed(GAME_AUTOMATION_HELP, title="Jogos e publicações automáticas"))
    pages.append(embed(RARITY_HELP, title="Raridade dos cards"))
    return pages


class HelpView(PaginatedView):
    def __init__(self, pages, owner_id):
        super().__init__(timeout=180)
        self.pages = pages
        self.owner_id = owner_id
        self.index = 0
        self.update_buttons()

    def update_buttons(self):
        self.update_page_buttons(self.index == 0, self.index == len(self.pages) - 1)

    async def interaction_check(self, interaction):
        return await self.check_owner(
            interaction, self.owner_id, "Esta ajuda pertence a outra pessoa."
        )

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction, button):
        self.index -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)

    @discord.ui.button(label="Próxima", style=discord.ButtonStyle.secondary)
    async def next_page(self, interaction, button):
        self.index += 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)


class General(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="ping", description="Veja se o bot está respondendo")
    async def ping(self, interaction: discord.Interaction):
        await respond(interaction, "Pong! 🏓", ephemeral=False)

    @app_commands.command(name="ajuda", description="Veja os comandos disponíveis")
    async def help_command(self, interaction: discord.Interaction):
        pages = help_pages(self.bot.tree.get_commands(), interaction.permissions.value)
        view = HelpView(pages, interaction.user.id) if len(pages) > 1 else None
        await interaction.response.send_message(embed=pages[0], view=view, ephemeral=True)


async def setup(bot, container):
    await bot.add_cog(General(bot))
