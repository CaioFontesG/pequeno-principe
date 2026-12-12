import discord
import pytest
from discord.ext import commands

from pequeno_principe.bot.features import lol, steam, tft, xbox
from pequeno_principe.bot.game_commands import register_game


async def test_register_game_preserves_unknown_commands_after_known_ones():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
    try:
        for name in ("custom", "steam", "other", "tft"):

            async def callback(interaction: discord.Interaction):
                pass

            link = discord.app_commands.Command(name=name, description="Link", callback=callback)
            unlink = discord.app_commands.Command(
                name=name, description="Unlink", callback=callback
            )
            register_game(bot, name, link, unlink)
        for group_name in ("vincular", "desvincular"):
            group = bot.tree.get_command(group_name)
            assert [item.name for item in group.commands] == ["tft", "steam", "custom", "other"]
    finally:
        await bot.close()


@pytest.mark.parametrize("removed", ["TFT", "Steam", "LoL", "Xbox"])
async def test_game_groups_load_in_any_order_and_remove_cog_commands(removed):
    modules = (lol, steam, tft, xbox)
    bots = [commands.Bot(command_prefix="!", intents=discord.Intents.none()) for _ in range(2)]
    try:
        for bot, order in zip(bots, (modules, reversed(modules)), strict=True):
            for module in order:
                await module.setup(bot, None)
        trees = [
            sorted(
                (command.to_dict(bot.tree) for command in bot.tree.get_commands()),
                key=lambda c: c["name"],
            )
            for bot in bots
        ]
        assert trees[0] == trees[1]
        for group_name in ("vincular", "desvincular"):
            groups = [bot.tree.get_command(group_name) for bot in bots]
            assert [item.name for item in groups[0].commands] == ["tft", "steam", "lol", "xbox"]
            assert groups[0].to_dict(bots[0].tree) == groups[1].to_dict(bots[1].tree)
        await bots[0].remove_cog(removed)
        for group_name in ("vincular", "desvincular"):
            names = [item.name for item in bots[0].tree.get_command(group_name).commands]
            assert names == [
                name for name in ("tft", "steam", "lol", "xbox") if name != removed.lower()
            ]
    finally:
        for bot in bots:
            await bot.close()
