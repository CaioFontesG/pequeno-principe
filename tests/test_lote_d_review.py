from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.achievement_cards import escape_text
from pequeno_principe.bot.achievement_publisher import (
    DiscordAchievementPublisher,
    GamePassPresenter,
)
from pequeno_principe.bot.deals_publisher import DealsPresenter, DiscordDealsPublisher
from pequeno_principe.domain.deals import Deal
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.domain.images import https_url
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.message_deliveries import SQLiteDeliveryLedger
from pequeno_principe.infra.openxbl_mappers import catalog_image, game_pass_game
from pequeno_principe.infra.store_covers import XboxStoreCovers
from pequeno_principe.ports.messages import SendResult, SendStatus
from pequeno_principe.services.deals import DealsService
from pequeno_principe.services.game_pass_digest import GamePassDigest


@pytest.fixture
async def ledger(tmp_path):
    db = Database(tmp_path / "review.db")
    await db.open()
    await db.migrate()
    yield SQLiteDeliveryLedger(db)
    await db.close()


def deal(platform, i):
    return Deal(platform, str(i), f"Jogo {i:02}", 100, 50, 50, "https://example.com")


async def test_deals_ledger_tracks_selection_and_prices(ledger):
    sink = SimpleNamespace(send=AsyncMock(return_value=SendResult(SendStatus.SENT, 1)))
    pub = DiscordDealsPublisher(None, None, None, sink=sink, ledger=ledger)
    items = [deal("steam", i) for i in range(10)]
    assert await pub.publish_deals(1, {"steam": items})
    assert await pub.publish_deals(1, {"steam": items})
    changed = items[:5] + [deal("steam", i) for i in range(10, 15)]
    assert await pub.publish_deals(1, {"steam": changed})
    changed[0] = replace(changed[0], price=40)
    assert await pub.publish_deals(1, {"steam": changed})
    assert sink.send.await_count == 3


async def test_deals_stores_succeed_independently(ledger):
    sink = SimpleNamespace(
        send=AsyncMock(
            side_effect=[
                SendResult(SendStatus.SENT, 1),
                SendResult(SendStatus.UNAVAILABLE),
                SendResult(SendStatus.SENT, 2),
            ]
        ),
        find=AsyncMock(return_value=None),
    )
    pub = DiscordDealsPublisher(None, None, None, sink=sink, ledger=ledger)
    pub.deal_guilds = AsyncMock(return_value=[1])
    providers = [
        SimpleNamespace(platform=p, deals=AsyncMock(return_value=[deal(p, 1)]))
        for p in ("steam", "xbox")
    ]
    digests = {}
    repo = SimpleNamespace(
        check=AsyncMock(),
        digest=AsyncMock(side_effect=lambda g, p: digests.get(p)),
        save_digest=AsyncMock(side_effect=lambda g, p, ids, now: digests.update({p: ids})),
    )
    following = SimpleNamespace(list_followed_games=AsyncMock(return_value=[]))
    clock = SimpleNamespace(now=lambda: datetime.now(UTC))
    service = DealsService(providers, repo, following, clock)
    await service.run(pub)
    assert set(digests) == {"steam"}
    providers[0].deals.side_effect = RuntimeError()
    await service.run(pub)
    assert set(digests) == {"steam", "xbox"}
    assert sink.send.await_count == 3


async def test_game_pass_recovers_individual_games_when_queue_changes(ledger):
    sink = SimpleNamespace(send=AsyncMock(return_value=SendResult(SendStatus.SENT, 1)))
    publisher = DiscordAchievementPublisher(None, None, None, sink=sink, ledger=ledger)
    games = [GamePassGame(i, i, queued_at="1" if i != "C" else "2") for i in "ABC"]
    pending = games[:2]
    marked = []

    async def mark(platform, guild, batch):
        marked.extend(g.product_id for g in batch)
        if len(marked) == 2:
            raise RuntimeError()

    repo = SimpleNamespace(
        pending_game_pass=AsyncMock(side_effect=lambda *args: {1: pending}),
        delivered_game_pass=mark,
    )
    digest = GamePassDigest("xbox", None, repo, None)
    await digest._deliver(publisher, [1], datetime.now(UTC))
    pending = games
    await digest._deliver(publisher, [1], datetime.now(UTC))
    assert sink.send.await_count == 2
    assert marked == ["A", "B", "A", "B", "C"]
    assert [len(call.args[3]) for call in sink.send.await_args_list] == [2, 1]


async def test_game_pass_chunks_group_at_ten(ledger):
    sink = SimpleNamespace(send=AsyncMock(return_value=SendResult(SendStatus.SENT, 1)))
    publisher = DiscordAchievementPublisher(None, None, None, sink=sink, ledger=ledger)
    games = [GamePassGame(str(i), str(i), queued_at="1") for i in range(12)]
    delivered = AsyncMock()
    assert await publisher.publish_game_pass(1, games, delivered)
    assert [len(call.args[3]) for call in sink.send.await_args_list] == [10, 2]
    assert [len(call.args[0]) for call in delivered.await_args_list] == [10, 2]


@pytest.mark.parametrize(
    "url",
    [
        "https://host:bad/a",
        "https://host:99999/a",
        "https://host/a<b",
        "https://host/a b",
        "https://host/" + "x" * 2048,
    ],
)
async def test_invalid_images_are_removed(url):
    assert https_url(url) is None
    xbox_url = url.replace("host", "store-images.s-microsoft.com")
    images = [{"ImagePurpose": "BoxArt", "Uri": xbox_url}]
    assert catalog_image(images) is None
    client = XboxStoreCovers(session=object())
    client._fetch = AsyncMock(
        return_value={"Products": [{"ProductId": "A", "LocalizedProperties": [{"Images": images}]}]}
    )
    assert await client.covers(["A"]) == {}
    assert (
        DealsPresenter().card(("xbox", [replace(deal("xbox", 1), cover_url=xbox_url)])).hero_url
        is None
    )


def test_player_name_and_line_markdown_are_safe():
    name = "<@123> <@&123> <#123> @everyone @here **x**"
    guild = SimpleNamespace(get_member=lambda _: SimpleNamespace(display_name=name))
    pub = DiscordAchievementPublisher(None, None, None, sink=SimpleNamespace())
    safe = pub.player(guild, 1)
    for mention in ("<@123>", "<@&123>", "<#123>", "@everyone", "@here", "**x**"):
        assert mention not in safe
    for prefix in ("1. ", "2) ", "# ", "-# ", "> ", "- ", "* "):
        assert not escape_text(prefix + "texto", 100).startswith(prefix)
    assert escape_text("bônus 1.5x", 100) == "bônus 1.5x"


def test_product_id_and_store_link():
    item = {"ProductId": "bad)", "LocalizedProperties": [{"ProductTitle": "Jogo"}]}
    game = game_pass_game(item)
    assert game.store_url is None
    assert not GamePassPresenter().card(game).fields
    game = replace(game, store_url="https://example.com/(game)")
    assert "%28game%29" in GamePassPresenter().card(game).fields[0][1]
