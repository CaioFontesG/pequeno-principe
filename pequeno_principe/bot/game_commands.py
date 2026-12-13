import logging
import unicodedata

import discord
from discord import app_commands

from pequeno_principe.bot.confirmation import Confirm
from pequeno_principe.bot.responses import respond
from pequeno_principe.ports.game_stats import GameNotFound, GameSourceError

logger = logging.getLogger(__name__)


def parse_riot_id(riot_id):
    riot_id = "".join(char for char in riot_id if unicodedata.category(char) != "Cf")
    parts = riot_id.rsplit("#", 1)
    if len(parts) != 2 or not all(part.strip() for part in parts):
        return None
    return tuple(part.strip() for part in parts)


async def link_riot_account(interaction, riot_id, region, link, *options, game="unknown"):
    parts = parse_riot_id(riot_id)
    if parts is None:
        await respond(interaction, "Informe seu Riot ID no formato Nick#TAG.")
        return False
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        await link(interaction.guild_id, interaction.user.id, *parts, region, *options)
    except GameNotFound as error:
        logger.warning("Falha ao vincular jogo=%s erro=%s", game, type(error).__name__)
        await respond(interaction, "Não encontrei esse Riot ID. Confira nome, tag e região.")
    except GameSourceError as error:
        logger.warning(
            "Falha ao vincular jogo=%s erro=%s status=%s",
            game,
            type(error).__name__,
            getattr(error, "status", None),
        )
        await respond(interaction, "Não consegui consultar a Riot agora. Tente novamente.")
    else:
        return True
    return False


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


def unregister_game(bot, game):
    for name in ("vincular", "desvincular"):
        group = bot.tree.get_command(name)
        if group is not None:
            group.remove_command(game)
            if not group.commands:
                bot.tree.remove_command(name)
