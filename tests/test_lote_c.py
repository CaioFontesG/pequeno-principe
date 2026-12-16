from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.features.economy import earning_summary
from pequeno_principe.bot.features.fun import Fun
from pequeno_principe.bot.features.game_following import GameFollowing
from pequeno_principe.bot.features.reminders import Reminders
from pequeno_principe.bot.features.shop import Shop
from pequeno_principe.bot.features.stats import Stats
from pequeno_principe.domain.economy import daily_reward
from pequeno_principe.domain.shop import ITEMS
from pequeno_principe.services.game_following import GameFollowingService
from pequeno_principe.services.guide import GuideService


def interaction():
    return SimpleNamespace(
        guild_id=1,
        user=SimpleNamespace(id=2, voice=None, display_name="Pessoa"),
        response=SimpleNamespace(
            defer=AsyncMock(), send_message=AsyncMock(), is_done=lambda: False
        ),
        followup=SimpleNamespace(send=AsyncMock()),
        is_expired=lambda: False,
    )


def test_economy_explanation_and_daily_limit():
    assert daily_reward(1) == 100
    assert daily_reward(8) == daily_reward(20) == 170
    assert "2 por mensagem" in earning_summary()
    assert "2+ pessoas" in earning_summary()


@pytest.mark.parametrize("publico", [False, True])
async def test_personal_stats_visibility(publico):
    i = interaction()
    i.guild = SimpleNamespace(get_member=lambda _: None)
    service = SimpleNamespace(stats=AsyncMock(return_value=((0, 0), ([], []), (1, 2, 1, 1))))
    cog = Stats(
        None, SimpleNamespace(stats=service, clock=SimpleNamespace(now=lambda: datetime.now(UTC)))
    )
    cog.flush = AsyncMock()
    await cog.show(i, i.user, None, publico)
    assert i.response.defer.await_args.kwargs["ephemeral"] is (not publico)


@pytest.mark.parametrize("origin,expected", [("call", "canal de voz"), ("lista", "vírgula")])
async def test_draw_errors_are_private(origin, expected):
    i = interaction()
    cog = Fun(None, SimpleNamespace(fun=None))
    await Fun.draw.callback(cog, i, SimpleNamespace(value=origin))
    assert expected in i.response.send_message.await_args.kwargs["embed"].description
    assert i.response.send_message.await_args.kwargs["ephemeral"] is True
    i.response.defer.assert_not_awaited()


async def test_followed_games_autocomplete_filters_before_limit():
    games = [(str(n), f"Jogo {n}", 1) for n in range(30)]
    repo = SimpleNamespace(
        list_games=AsyncMock(return_value=games),
        followers=AsyncMock(side_effect=lambda guild, key: [2] if key == "29" else [3]),
    )
    cog = GameFollowing(None, SimpleNamespace(game_following=GameFollowingService(repo, None)))
    choices = await cog.followed_autocomplete(interaction(), "")
    assert [c.value for c in choices] == ["Jogo 29"]


@pytest.mark.parametrize("enough", [False, True])
async def test_shop_previews_balance_and_disables_confirmation(enough):
    i = interaction()
    price = ITEMS["cor"].price
    cog = Shop.__new__(Shop)
    cog.wallet = SimpleNamespace(balance=AsyncMock(return_value=price if enough else price - 1))
    cog.service = None
    await cog.prepare(i, "cor", "#123456")
    args = i.followup.send.await_args.kwargs
    assert args["view"].confirm.disabled is (not enough)
    assert ("Saldo após" if enough else "Faltam 1 moedas") in args["embed"].description
    args["view"].stop()


@pytest.mark.parametrize("published", [True, False])
@pytest.mark.parametrize("embeds", [True, False])
async def test_welcome_uses_shared_command_ids_and_published_guide(monkeypatch, published, embeds):
    channel = SimpleNamespace(
        send=AsyncMock(), permissions_for=lambda _: SimpleNamespace(embed_links=embeds)
    )
    monkeypatch.setattr(
        "pequeno_principe.bot.features.reminders.resolve_posting_channel",
        AsyncMock(return_value=channel),
    )
    repo = SimpleNamespace(
        channel=AsyncMock(return_value=42),
        messages=AsyncMock(return_value=[1] if published else []),
    )
    guide = SimpleNamespace(fetch_ids=AsyncMock(return_value={"ajuda": 123}))
    cog = Reminders.__new__(Reminders)
    cog.bot = SimpleNamespace(get_cog=lambda _: guide)
    cog.guide = GuideService(repo)
    cog.container = SimpleNamespace(
        guild_settings=None,
        random=SimpleNamespace(choice=lambda messages: messages[0]),
        clock=SimpleNamespace(now=lambda: datetime.now(UTC)),
    )
    await cog.on_member_join(
        SimpleNamespace(
            bot=False,
            id=2,
            guild=SimpleNamespace(id=1, me=object()),
            display_name="Pessoa",
            display_avatar=None,
        )
    )
    args = channel.send.await_args
    assert "<@2>" in args.args[0]
    assert (args.kwargs["embed"] is not None) is embeds
    hint = args.kwargs["embed"].fields[0].value if embeds else args.args[0]
    assert "</ajuda:123>" in hint
    assert ("<#42>" in hint) is published
    assert [user.id for user in args.kwargs["allowed_mentions"].users] == [2]
