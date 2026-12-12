import discord
from discord import app_commands

from pequeno_principe.bot.confirmation import Confirm


def parse_riot_id(riot_id):
    parts = riot_id.rsplit("#", 1)
    if len(parts) != 2 or not all(part.strip() for part in parts):
        return None
    return tuple(part.strip() for part in parts)


def paginate_lines(lines):
    pages = []
    for line in lines:
        if not pages or len(pages[-1]) + len(line) + 1 > 3500:
            pages.append(line)
        else:
            pages[-1] += "\n" + line
    return pages


def riot_ranking_lines(ranking):
    return [
        f"{i}º · {discord.utils.escape_markdown(link.name)[:60]} · "
        f"{rank.tier.value} {rank.division or ''} · {rank.points} PdL"
        for i, (link, rank) in enumerate(ranking[:25], 1)
    ]


async def confirm_unlink(interaction, action, message):
    view = Confirm(interaction.user.id, action)
    await interaction.response.send_message(message, ephemeral=True, view=view)
    view.message = await interaction.original_response()


def region_choices():
    return [
        app_commands.Choice(name=name, value=value)
        for name, value in [
            ("Brasil", "br1"),
            ("América do Norte", "na1"),
            ("América Latina Norte", "la1"),
            ("América Latina Sul", "la2"),
            ("Europa Oeste", "euw1"),
            ("Europa Nordeste", "eun1"),
            ("Coreia", "kr"),
            ("Japão", "jp1"),
            ("Oceania", "oc1"),
        ]
    ]


def register_game(bot, game, link, unlink):
    for name, description, command in (
        ("vincular", "Vincule uma conta de jogo", link),
        ("desvincular", "Desvincule uma conta de jogo", unlink),
    ):
        group = bot.tree.get_command(name)
        if group is None:
            group = app_commands.Group(name=name, description=description, guild_only=True)
            bot.tree.add_command(group)
        group.add_command(command)
        # Group.commands preserves insertion order; rebuild with the public API.
        commands = {item.name: item for item in group.commands}
        for item in list(group.commands):
            group.remove_command(item.name)
        known = ("tft", "steam", "lol", "xbox")
        for key in (*known, *(key for key in commands if key not in known)):
            if key in commands:
                group.add_command(commands[key])


def unregister_game(bot, game):
    for name in ("vincular", "desvincular"):
        group = bot.tree.get_command(name)
        if group is not None:
            group.remove_command(game)
            if not group.commands:
                bot.tree.remove_command(name)
