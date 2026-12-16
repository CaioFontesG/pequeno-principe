from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from pequeno_principe.bot.deals_publisher import DealsPresenter, DiscordDealsPublisher, _line
from pequeno_principe.bot.features.game_following import GameFollowing
from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.deals import Deal
from pequeno_principe.services.scheduler import Scheduler


def deal(name="Jogo [especial]", product_id="1"):
    return Deal("steam", product_id, name, 10000, 5000, 50, "https://example.com/game", 123)


def publisher(channel=None):
    guild = SimpleNamespace(id=1, get_channel=Mock(return_value=channel), get_member=Mock())
    bot = SimpleNamespace(guilds=[guild], get_guild=Mock(return_value=guild))
    channels = SimpleNamespace(get_channel=AsyncMock(return_value=42))
    following = SimpleNamespace(remove_member_follows=AsyncMock())
    return DiscordDealsPublisher(bot, channels, following), guild


@pytest.mark.asyncio
async def test_publish_and_missing_channel():
    channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=1)))
    pub, guild = publisher(channel)
    pub.batches.sink.sleep = AsyncMock()
    assert await pub.deal_guilds() == [1]
    assert await pub.publish_deals(1, {"steam": [deal()]})
    sent = channel.send.await_args.kwargs
    text = sent["embeds"][0].description
    assert "[Jogo especial](https://example.com/game)" in text
    assert "~~R$ 100,00~~ **R$ 50,00**" in text
    mentions = sent["allowed_mentions"]
    assert not mentions.everyone and not mentions.roles and not mentions.users
    assert not mentions.replied_user
    guild.get_channel.return_value = None
    assert not await pub.publish_deals(1, {"steam": [deal()]})


def test_chunks_preserve_links():
    deals = [deal(f"{i:02} " + "J" * 290, str(i)) for i in range(30)]
    description = DealsPresenter().card(("steam", deals)).description
    lines = description.splitlines()
    offer_lines = [line for line in lines if line.startswith("[")]
    assert len(description) <= 4096
    assert 0 < len(offer_lines) < len(deals)
    assert offer_lines == [_line(item) for item in deals[: len(offer_lines)]]
    assert all(line.count("](") == 1 and ")" in line for line in offer_lines)
    assert lines[-1] == f"… e mais {len(deals) - len(offer_lines)}"


@pytest.mark.asyncio
async def test_ex_member_and_closed_dm():
    pub, guild = publisher()
    guild.get_member.return_value = None
    response = SimpleNamespace(status=404, reason="Not Found")
    guild.fetch_member = AsyncMock(side_effect=discord.NotFound(response, "missing"))
    assert await pub.alert_user(7, [(1, deal())])
    pub.following.remove_member_follows.assert_awaited_once_with(1, 7)
    guild.get_member.return_value = object()
    user = SimpleNamespace(send=AsyncMock(side_effect=discord.Forbidden(response, "closed")))
    pub.bot.get_user = Mock(return_value=user)
    assert await pub.alert_user(7, [(1, deal())])


@pytest.mark.asyncio
async def test_alert_truncates_to_one_embed_with_highest_discounts():
    pub, guild = publisher()
    guild.get_member.return_value = object()
    user = SimpleNamespace(send=AsyncMock())
    pub.bot.get_user = Mock(return_value=user)
    items = [
        (
            1,
            Deal(
                "steam",
                str(i),
                f"Jogo {i} " + "x" * 200,
                10000,
                5000,
                i,
                "https://example.com",
                123,
            ),
        )
        for i in range(100)
    ]
    assert await pub.alert_user(7, items)
    user.send.assert_awaited_once()
    message = user.send.await_args.kwargs["embed"]
    text = message.description
    assert len(text) <= 4096
    assert "Jogo 99 " in text
    assert "Jogo 0 " not in text
    assert "… e mais " in text
    assert "Para parar, use /jogo promocoes avisar:False no servidor." in message.footer.text


@pytest.mark.asyncio
async def test_opt_out():
    deals = SimpleNamespace(set_alerts=AsyncMock())
    cog = GameFollowing(None, SimpleNamespace(game_following=object(), deals=deals))
    interaction = SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=7),
        response=SimpleNamespace(defer=AsyncMock(), is_done=Mock(return_value=True)),
        is_expired=Mock(return_value=False),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    await GameFollowing.promotions.callback(cog, interaction, False)
    deals.set_alerts.assert_awaited_once_with(1, 7, False)


@pytest.mark.parametrize("integration", [None, "OPENXBL_API_KEY", "STEAM_API_KEY"])
def test_container_wiring(monkeypatch, tmp_path, integration):
    monkeypatch.setenv("DISCORD_TOKEN", "token")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))
    for key in ("OPENXBL_API_KEY", "STEAM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    if integration:
        monkeypatch.setenv(integration, "fake")
    container = Container(Settings.from_env(load_file=False))
    container.create_bot()
    assert bool(container.deals) == bool(integration)
    assert any(isinstance(p, Scheduler) for p in container.pollers) == bool(integration)
    assert any(spec[0] == "deals" for spec in container.game_channel_specs) == bool(integration)
