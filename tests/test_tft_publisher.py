from types import SimpleNamespace
from unittest.mock import AsyncMock

from pequeno_principe.bot.features.config import Config
from pequeno_principe.bot.features.lol import LoL
from pequeno_principe.bot.features.tft import TFT
from pequeno_principe.bot.game_publisher import DiscordGamePublisher
from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.domain.game_events import EventBatch, MatchResult, RankedMatchEvent
from pequeno_principe.domain.game_stats import GameLink, Mastery, Queue


class Repository:
    def __init__(self):
        self.channels = {}
        self.deliveries = set()

    async def get_channel(self, guild, key):
        return self.channels.get((guild, key))

    async def set_channel(self, guild, key, channel):
        self.channels[guild, key] = channel

    async def was_delivered(self, guild, game, key):
        return (guild, game, key) in self.deliveries

    async def mark_delivered(self, guild, game, key):
        self.deliveries.add((guild, game, key))


async def test_publisher_groups_and_deduplicates_with_limits():
    repo = Repository()
    repo.channels[1, "tft"] = 10
    channel = SimpleNamespace(send=AsyncMock())
    guild = SimpleNamespace(get_channel=lambda channel_id: channel if channel_id == 10 else None)
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: guild), repo, TftPresenter(None)
    )
    results = tuple(
        MatchResult(GameLink(1, i, "tft", "Jogador", "BR", str(i)), 2, 8, (), (), None)
        for i in range(12)
    )
    match = RankedMatchEvent("tft", 1, Queue.RANKED_TFT, "m", results)
    batch = EventBatch((), (match,))
    await publisher.publish(1, "tft", batch)
    await publisher.publish(1, "tft", batch)
    assert channel.send.await_count == 2
    assert repo.deliveries == {(1, "tft", f"match:m:player:{i}") for i in range(12)}
    for call in channel.send.await_args_list:
        embeds = call.kwargs["embeds"]
        assert len(embeds) <= 10
        assert sum(len(message) for message in embeds) <= 6000
        assert all(len(message.fields) <= 25 for message in embeds)
        assert call.kwargs["allowed_mentions"].to_dict() == {"parse": [], "users": []}


async def test_missing_channel_does_not_record_delivery():
    repo = Repository()
    publisher = DiscordGamePublisher(
        SimpleNamespace(get_guild=lambda _: None), repo, TftPresenter(None)
    )
    link = GameLink(1, 2, "tft", "Nome", "BR", "puuid")
    match = RankedMatchEvent(
        "tft", 1, Queue.RANKED_TFT, "a", (MatchResult(link, 1, 8, (), (), None),)
    )
    await publisher.publish(1, "tft", EventBatch((), (match,)))
    assert not repo.deliveries


async def test_command_without_key_is_ephemeral():
    interaction = SimpleNamespace(
        is_expired=lambda: False,
        response=SimpleNamespace(is_done=lambda: False, send_message=AsyncMock()),
    )
    cog = TFT(SimpleNamespace(tft_source=None))
    await cog.ranking.callback(cog, interaction)
    sent = interaction.response.send_message.await_args.kwargs
    assert sent["ephemeral"] is True
    assert sent["embed"].description == "Integração com o TFT não configurada."


async def test_lol_mastery_command_shows_top_ten_by_points():
    link = GameLink(1, 2, "lol", "Jogador", "BR", "puuid")
    masteries = tuple(Mastery(i, 10, i * 100) for i in range(15))
    names = SimpleNamespace(resolve=AsyncMock(side_effect=lambda _, champion: champion))
    container = SimpleNamespace(
        lol_source=object(),
        lol_links=SimpleNamespace(get_link=AsyncMock(return_value=link)),
        lol_queries=SimpleNamespace(masteries=AsyncMock(return_value=masteries)),
        game_names=names,
    )
    interaction = SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2),
        is_expired=lambda: False,
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    cog = LoL(container)
    await cog.lol_mastery.callback(cog, interaction)
    assert [call.args[1] for call in names.resolve.await_args_list] == [
        str(i) for i in range(14, 4, -1)
    ]
    embed = interaction.followup.send.await_args.kwargs["embed"]
    assert len(embed.description.splitlines()) == 10
    assert len(embed.description) <= 4096 and len(embed) <= 6000


async def test_unlink_requires_confirmation_and_expires():
    from pequeno_principe.bot.features.riot import Riot

    links = SimpleNamespace(unlink=AsyncMock(return_value={"tft": True, "lol": True}))
    message = SimpleNamespace(edit=AsyncMock())
    interaction = SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2),
        response=SimpleNamespace(send_message=AsyncMock()),
        original_response=AsyncMock(return_value=message),
    )
    cog = Riot(SimpleNamespace(riot_links=links))
    await cog.unlink(interaction)
    view = interaction.response.send_message.await_args.kwargs["view"]
    links.unlink.assert_not_awaited()
    assert interaction.response.send_message.await_args.kwargs["ephemeral"]
    await view.on_timeout()
    assert message.edit.await_args.kwargs["content"] == "⏰ Confirmação expirada"
    assert all(child.disabled for child in view.children)

    await cog.unlink(interaction)
    view = interaction.response.send_message.await_args.kwargs["view"]
    confirmation = SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2),
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
        edit_original_response=AsyncMock(),
        is_expired=lambda: False,
    )
    await view.confirm.callback(confirmation)
    links.unlink.assert_awaited_once_with(1, 2)


async def test_config_games_is_idempotent():
    repo = Repository()
    category = SimpleNamespace(name="🎮 Jogos", text_channels=[])
    channels = {}

    async def create_channel(name, *, category):
        channel = SimpleNamespace(name=name, id=len(channels) + 1)
        channels[channel.id] = channel
        category.text_channels.append(channel)
        return channel

    guild = SimpleNamespace(
        id=1,
        categories=[category],
        get_channel=channels.get,
        create_text_channel=AsyncMock(side_effect=create_channel),
    )
    interaction = SimpleNamespace(
        guild=guild,
        is_expired=lambda: False,
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    specs = (
        ("achievements", "conquistas", "🏆・conquistas"),
        ("tft", "tft", "♟️・tft"),
        ("lol", "lol", "⚔️・lol"),
    )
    cog = Config(SimpleNamespace(game_channels=repo, game_channel_specs=specs))
    await cog.games.callback(cog, interaction)
    first = interaction.followup.send.await_args.kwargs["embed"].description
    assert "Categoria 🎮 Jogos: reaproveitada" in first
    assert all(f"<#{channel_id}>: criado" in first for channel_id in (1, 2, 3))
    await cog.games.callback(cog, interaction)
    second = interaction.followup.send.await_args.kwargs["embed"].description
    assert second.count("já existia (reaproveitado)") == 3
    assert guild.create_text_channel.await_count == 3

    await cog.games.callback(cog, interaction, conquistas=channels[2])
    chosen = interaction.followup.send.await_args.kwargs["embed"].description
    assert "<#2>: você escolheu" in chosen
    await cog.games.callback(cog, interaction, lol=channels[2])
    assert "<#2>: você escolheu" in interaction.followup.send.await_args.kwargs["embed"].description


async def test_config_games_without_integrations_creates_nothing():
    guild = SimpleNamespace(create_category=AsyncMock(), create_text_channel=AsyncMock())
    interaction = SimpleNamespace(
        guild=guild,
        is_expired=lambda: False,
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    cog = Config(SimpleNamespace(game_channel_specs=()))
    await cog.games.callback(cog, interaction)
    assert "Nenhuma integração" in interaction.followup.send.await_args.kwargs["embed"].description
    guild.create_category.assert_not_awaited()
    guild.create_text_channel.assert_not_awaited()


async def test_config_games_creates_category():
    category = SimpleNamespace(name="🎮 Jogos", text_channels=[])
    channel = SimpleNamespace(id=5)
    guild = SimpleNamespace(
        id=1,
        categories=[],
        get_channel=lambda _: None,
        create_category=AsyncMock(return_value=category),
        create_text_channel=AsyncMock(return_value=channel),
    )
    interaction = SimpleNamespace(
        guild=guild,
        is_expired=lambda: False,
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    cog = Config(
        SimpleNamespace(
            game_channels=Repository(),
            game_channel_specs=(("achievements", "conquistas", "🏆・conquistas"),),
        )
    )
    await cog.games.callback(cog, interaction)
    assert (
        "Categoria 🎮 Jogos: criada"
        in interaction.followup.send.await_args.kwargs["embed"].description
    )
