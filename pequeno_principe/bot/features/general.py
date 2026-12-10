import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, respond


def help_pages(command_list, permissions):
    categories = {}

    def walk(command, prefix="", category="Geral", inherited=0):
        required = inherited | (
            command.default_permissions.value if command.default_permissions else 0
        )
        if required and (permissions & required) != required:
            return
        name = f"{prefix} {command.name}".strip()
        if isinstance(command, app_commands.Group):
            for child in command.commands:
                walk(child, name, command.name if not prefix else category, required)
        else:
            categories.setdefault(category, []).append(f"`/{name}` — {command.description}")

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
    # One embed per message keeps total well below Discord's 6000 character limit.
    return pages or [embed("Nenhum comando disponível.", title="Ajuda")]


class General(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="ping", description="Veja se o bot está respondendo")
    async def ping(self, interaction: discord.Interaction):
        await respond(interaction, "Pong! 🏓", ephemeral=False)

    @app_commands.command(name="ajuda", description="Veja os comandos disponíveis")
    async def help_command(self, interaction: discord.Interaction):
        pages = help_pages(self.bot.tree.get_commands(), interaction.permissions.value)
        await interaction.response.send_message(embed=pages[0], ephemeral=True)
        for page in pages[1:]:
            await interaction.followup.send(embed=page, ephemeral=True)


async def setup(bot, container):
    await bot.add_cog(General(bot))
