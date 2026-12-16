import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from pequeno_principe.bot.achievement_publisher import DiscordAchievementPublisher
from pequeno_principe.bot.message_sink import DiscordMessageSink, decode_nonce, encode_nonce
from pequeno_principe.domain.achievements import AchievementEvent, AchievementKind, LinkedPlayer
from pequeno_principe.domain.cards import Card
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.message_deliveries import SQLiteDeliveryLedger
from pequeno_principe.ports.messages import Delivery, SendResult, SendStatus
from pequeno_principe.services.batch_publisher import BatchPublisher


@pytest.fixture
async def ledger(tmp_path):
    db = Database(tmp_path / "ledger.db")
    await db.open()
    await db.migrate()
    yield SQLiteDeliveryLedger(db)
    await db.close()


async def test_ledger_and_migration(ledger):
    db = ledger.database
    sql = await asyncio.to_thread(
        Path("pequeno_principe/infra/migrations/042_message_deliveries.sql").read_text,
        encoding="utf-8",
    )
    async with db.connection() as conn:
        await conn.executescript(sql)
        await conn.executescript(sql)
    await ledger.begin(1, "c", "b", "first")
    await ledger.begin(1, "c", "b", "second")
    await ledger.begin(2, "c", "b", "other")
    assert (await ledger.get(1, "c", "b")).nonce == "first"
    assert (await ledger.get(1, "c", "b")).created_at.tzinfo == UTC
    await ledger.confirm(1, "c", "b", 42)
    assert (await ledger.get(1, "c", "b")).message_id == 42
    assert (await ledger.get(2, "c", "b")).message_id is None
    async with db.connection() as conn:
        await conn.execute(
            "UPDATE message_deliveries SET created_at = ? WHERE guild_id = 1",
            ((datetime.now(UTC) - timedelta(days=8)).isoformat(),),
        )
    await ledger.begin(3, "c", "b", "new")
    assert await ledger.get(1, "c", "b") is None
    assert await ledger.get(2, "c", "b") is not None


def test_marker_roundtrip():
    for footer, expected in (
        ("", "#abc012"),
        ("texto", "texto · #abc012"),
        ("x" * 2048, "x" * 2038 + " · #abc012"),
    ):
        value = encode_nonce(footer, "abc0123456789abcdef012345")
        assert value == expected
        assert len(value) <= 2048
        assert decode_nonce(value) == "abc012"
    assert decode_nonce("texto") is None
    assert decode_nonce("#ABC012") is None
    assert decode_nonce("#abc012 extra") is None


async def test_find_filters_author_and_history():
    now = datetime.now(UTC)
    bot_user = object()
    other_user = object()

    def message(author, text, message_id):
        return SimpleNamespace(
            author=author,
            embeds=[SimpleNamespace(footer=SimpleNamespace(text=text))],
            id=message_id,
        )

    async def history(**kwargs):
        assert kwargs == {"limit": 50, "after": now - timedelta(minutes=1)}
        yield message(other_user, "#abc012", 1)
        yield message(bot_user, "#abcdef", 2)
        yield message(bot_user, "rodapé · #abc012", 3)

    channel = SimpleNamespace(history=history)
    bot = SimpleNamespace(
        user=bot_user, get_guild=lambda _: SimpleNamespace(get_channel=lambda _: channel)
    )
    sink = DiscordMessageSink(bot, SimpleNamespace(get_channel=AsyncMock(return_value=42)))
    assert await sink.find(1, "c", "abc012345678", now) == 3


async def test_find_scans_more_than_first_50_messages():
    now = datetime.now(UTC)
    user = object()
    messages = [
        SimpleNamespace(
            id=i,
            author=user,
            embeds=[
                SimpleNamespace(footer=SimpleNamespace(text="#abc012" if i == 75 else "outro"))
            ],
        )
        for i in range(1, 101)
    ]

    async def history(*, limit, after):
        start = after.id if hasattr(after, "id") else 0
        for message in [m for m in messages if m.id > start][:limit]:
            yield message

    channel = SimpleNamespace(history=history)
    bot = SimpleNamespace(
        user=user, get_guild=lambda _: SimpleNamespace(get_channel=lambda _: channel)
    )
    sink = DiscordMessageSink(bot, SimpleNamespace(get_channel=AsyncMock(return_value=42)))
    assert await sink.find(1, "c", "abc012345678", now) == 75


async def test_image_groups_obey_limits_and_recover_last_embed_marker(ledger):
    user = object()
    messages = []

    async def send(**kwargs):
        message = SimpleNamespace(id=len(messages) + 1, author=user, embeds=kwargs["embeds"])
        messages.append(message)
        return message

    async def history(*, limit, after):
        for message in messages:
            yield message

    channel = SimpleNamespace(send=send, history=history)
    bot = SimpleNamespace(
        user=user, get_guild=lambda _: SimpleNamespace(get_channel=lambda _: channel)
    )
    sink = DiscordMessageSink(
        bot, SimpleNamespace(get_channel=AsyncMock(return_value=42)), sleep=AsyncMock()
    )
    presenter = SimpleNamespace(
        identity=str,
        card=lambda i: Card(
            str(i),
            "x" * 1500,
            footer="Pequeno Príncipe • TFT",
            url="https://example.com",
            extra_image_urls=("https://example.com/image.png",) * 2,
        ),
        header=lambda batch, index: "h",
    )
    delivered = AsyncMock()
    publisher = BatchPublisher(sink, ledger=ledger)
    await publisher.publish(1, "c", range(5), presenter, delivered)
    assert len(messages) == 2
    for message in messages:
        assert len(message.embeds) <= 10
        assert sum(len(embed) for embed in message.embeds) <= 6000
        assert decode_nonce(message.embeds[-1].footer.text)
        assert message.embeds[-3].footer.text == "Pequeno Príncipe • TFT"
        assert message.embeds[-1].footer.text == "#" + decode_nonce(message.embeds[-1].footer.text)
    nonce = decode_nonce(messages[0].embeds[-1].footer.text)
    assert await sink.find(1, "c", nonce, datetime.now(UTC)) == messages[0].id
    await publisher.publish(1, "c", range(5), presenter, delivered)
    assert len(messages) == 2


async def test_recovery_and_nonces(ledger):
    messages = {}
    calls = []

    async def send(guild, channel, header, cards, nonce=None):
        calls.append(nonce)
        messages[nonce] = len(calls)
        return SendResult(SendStatus.SENT, len(calls))

    sink = SimpleNamespace(
        send=send, find=AsyncMock(side_effect=lambda g, c, n, since: messages.get(n))
    )
    view = SimpleNamespace(identity=str, card=lambda i: Card(str(i), "x"), header=lambda b, i: "h")
    delivered = AsyncMock(side_effect=[RuntimeError(), None, None])
    publisher = BatchPublisher(sink, ledger=ledger)
    with pytest.raises(RuntimeError):
        await publisher.publish(1, "c", [1], view, delivered)
    assert await publisher.publish(1, "c", [1], view, delivered) is Delivery.DONE
    assert len(calls) == 1
    assert await publisher.publish(1, "c", [2], view, delivered) is Delivery.DONE
    assert len(calls[0]) <= 25 and calls[0] != calls[1]


async def test_sending_entry_find_or_retry(ledger):
    view = SimpleNamespace(identity=str, card=lambda i: Card(str(i), "x"), header=lambda b, i: "h")
    sink = SimpleNamespace(
        send=AsyncMock(side_effect=[RuntimeError(), SendResult(SendStatus.SENT, 9)]),
        find=AsyncMock(return_value=None),
    )
    publisher = BatchPublisher(sink, ledger=ledger)
    with pytest.raises(RuntimeError):
        await publisher.publish(1, "c", [1], view, AsyncMock())
    first = sink.send.await_args.kwargs["nonce"]
    await publisher.publish(1, "c", [1], view, AsyncMock())
    assert sink.send.await_args.kwargs["nonce"] == first
    assert sink.find.await_args.args[3].tzinfo == UTC
    sink.send.side_effect = RuntimeError()
    with pytest.raises(RuntimeError):
        await publisher.publish(1, "c", [2], view, AsyncMock())
    sink.find.return_value = 10
    delivered = AsyncMock()
    await publisher.publish(1, "c", [2], view, delivered)
    assert sink.send.await_count == 3
    delivered.assert_awaited_once()


async def test_confirm_failure_recovers_from_history(ledger):
    view = SimpleNamespace(identity=str, card=lambda i: Card(str(i), "x"), header=lambda b, i: "h")
    sink = SimpleNamespace(
        send=AsyncMock(return_value=SendResult(SendStatus.SENT, 7)),
        find=AsyncMock(return_value=7),
    )
    confirm = ledger.confirm
    ledger.confirm = AsyncMock(side_effect=[RuntimeError(), None])
    publisher = BatchPublisher(sink, ledger=ledger)
    with pytest.raises(RuntimeError):
        await publisher.publish(1, "c", [1], view, AsyncMock())
    ledger.confirm.side_effect = confirm
    delivered = AsyncMock()
    assert await publisher.publish(1, "c", [1], view, delivered) is Delivery.DONE
    sink.send.assert_awaited_once()
    delivered.assert_awaited_once()


async def test_unavailable_and_warning(caplog):
    channels = SimpleNamespace(get_channel=AsyncMock(return_value=42))
    bot = SimpleNamespace(get_guild=lambda _: None)
    sink = DiscordMessageSink(bot, channels, sleep=AsyncMock())
    for _ in range(2):
        assert (await sink.send(1, "c", "", [])).status is SendStatus.UNAVAILABLE
    assert len(caplog.records) == 1
    channels.get_channel.return_value = None
    assert (await sink.send(1, "c", "", [])).status is SendStatus.NOT_CONFIGURED
    channels.get_channel.return_value = 42
    response = SimpleNamespace(status=403, reason="Forbidden")
    channel = SimpleNamespace(send=AsyncMock(side_effect=discord.Forbidden(response, "")))
    bot.get_guild = lambda _: SimpleNamespace(get_channel=lambda _: channel)
    assert (await sink.send(1, "c", "", [])).status is SendStatus.UNAVAILABLE
    assert len(caplog.records) == 1


@pytest.mark.parametrize("error", [discord.Forbidden, discord.NotFound])
async def test_milestone_status(error, caplog):
    now = datetime.now(UTC)
    player = LinkedPlayer(1, 2, "xbox", "p", "name", now)
    event = AchievementEvent(AchievementKind.MILESTONE, player, "m", now, value=100)
    channels = SimpleNamespace(get_channel=AsyncMock(return_value=None))
    bot = SimpleNamespace(get_guild=lambda _: None)
    publisher = DiscordAchievementPublisher(bot, channels, SimpleNamespace(label="Xbox", unit="G"))
    assert await publisher.publish_milestone(event) is Delivery.NOT_CONFIGURED
    channels.get_channel.return_value = 42
    assert await publisher.publish_milestone(event) is Delivery.PENDING
    response = SimpleNamespace(status=403, reason="Forbidden")
    channel = SimpleNamespace(send=AsyncMock(side_effect=error(response, "")))
    bot.get_guild = lambda _: SimpleNamespace(
        get_channel=lambda _: channel, get_member=lambda _: None
    )
    assert await publisher.publish_milestone(event) is Delivery.PENDING
    assert len(caplog.records) == 1
