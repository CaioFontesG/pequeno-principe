import discord
import pytest
from discord.ext import commands

from pequeno_principe.bot.features import lol, riot, steam, tft, xbox


@pytest.mark.parametrize("removed", ["Riot", "Steam", "Xbox"])
async def test_game_groups_load_in_any_order_and_remove_cog_commands(removed):
    modules = (lol, riot, steam, tft, xbox)
    bots = [commands.Bot(command_prefix="!", intents=discord.Intents.none()) for _ in range(2)]
    try:
        for bot, order in zip(bots, (modules, reversed(modules)), strict=True):
            for module in order:
                await module.setup(bot, None)
        for group_name in ("vincular", "desvincular"):
            groups = [bot.tree.get_command(group_name) for bot in bots]
            assert all(
                {item.name for item in group.commands} == {"riot", "steam", "xbox"}
                for group in groups
            )
        await bots[0].remove_cog(removed)
        for group_name in ("vincular", "desvincular"):
            names = [item.name for item in bots[0].tree.get_command(group_name).commands]
            assert set(names) == {"riot", "steam", "xbox"} - {removed.lower()}
    finally:
        for bot in bots:
            await bot.close()
