from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
from discord.ext import commands

from pequeno_principe.bot.features import lol, riot, tft
from pequeno_principe.bot.features.lol import LoL
from pequeno_principe.domain.game_stats import GameLink, LolParticipant, Match, Queue, Rank, Tier
from pequeno_principe.infra.ttl_cache import TtlCache
from pequeno_principe.services.lol_profile import LolProfileService


async def test_lol_profile_calculates_and_caches_recent_matches():
    link = GameLink(1, 2, "lol", "name", "tag", "player")
    repository = SimpleNamespace(
        get_rank=AsyncMock(
            side_effect=lambda link, queue: (
                Rank(Tier.GOLD, "II", 10) if queue == Queue.RANKED_SOLO_5x5 else None
            )
        )
    )

    def participant(champion, win):
        return LolParticipant("player", champion, win, 2, 3, 4, 10, 100, 5, 1000, 0, 0, 1)

    history = SimpleNamespace(
        match_ids=AsyncMock(return_value=["a", "normal", "b"]),
        match=AsyncMock(
            side_effect=[
                Match("a", (participant("Ahri", True),), Queue.RANKED_SOLO_5x5),
                Match("normal", (participant("Lux", True),), queue_id=450),
                Match("b", (participant("Ahri", False),), Queue.RANKED_FLEX_SR),
            ]
        ),
    )
    service = LolProfileService(repository, history, TtlCache(60, 128))
    profile = await service.profile(link)
    assert profile.winrate == 50
    assert profile.champions == (("Ahri", 2),)
    assert len(profile.matches) == 2
    assert profile.ranks[Queue.RANKED_SOLO_5x5] == Rank(Tier.GOLD, "II", 10)
    assert await service.profile(link) == profile
    history.match_ids.assert_awaited_once()
    service.invalidate(1, 2)
    assert not service._cache


async def test_lol_commands_share_existing_link_groups_and_disabled_message():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
    await lol.setup(bot, None)
    await tft.setup(bot, None)
    await riot.setup(bot, None)
    assert {command.name for command in bot.tree.get_command("vincular").commands} == {"riot"}
    assert {command.name for command in bot.tree.get_command("desvincular").commands} == {"riot"}
    await bot.close()
    interaction = SimpleNamespace(
        response=SimpleNamespace(is_done=lambda: False, send_message=AsyncMock()),
        is_expired=lambda: False,
    )
    cog = LoL(SimpleNamespace(lol_source=None))
    assert not await cog.lol_enabled(interaction)
    assert (
        interaction.response.send_message.await_args.kwargs["embed"].description
        == "Integração com o LoL não configurada."
    )
    assert interaction.response.send_message.await_args.kwargs["ephemeral"]
