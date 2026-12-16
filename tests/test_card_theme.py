from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.card_theme import progress_bar, short_field, standard_footer, truncate
from pequeno_principe.bot.message_sink import decode_nonce
from pequeno_principe.domain.cards import Card, CardAuthor, validate_cards
from pequeno_principe.ports.messages import SendResult, SendStatus
from pequeno_principe.services.batch_publisher import BatchPublisher


def test_truncate_preserves_nested_parentheses_in_links():
    link = "[a](https://example.com/wiki/Foo_(bar))"
    for limit in range(1, len(link)):
        assert truncate(link + " extra", limit) == ""
    assert truncate(link + " extra", len(link)) == link


def test_footer_and_helpers():
    assert standard_footer("LoL") == "Pequeno Príncipe • LoL"
    footer = standard_footer("LoL", "abc123456")
    assert footer == "Pequeno Príncipe • LoL · #abc123"
    assert decode_nonce(footer) == "abc123"
    assert short_field("A", "B") == ("A", "B", True)
    assert progress_bar(3, 10) == "■■■□□□□□□□"
    for text in ("abc [nome](https://example.com) fim", "abc <t:123:F> fim", "abc **forte** fim"):
        assert truncate(text, 8) == "abc "
    for markup in ("***forte***", "**forte**", "*forte*", "[a](https://x)", "<t:123:F>", r"\*"):
        for limit in range(4, 4 + len(markup)):
            assert truncate("abc " + markup + " fim", limit) == "abc "


def test_discord_limits():
    fields = tuple(("n", "v", True) for _ in range(25))
    validate_cards([Card("a", "b", fields=fields)])
    with pytest.raises(ValueError):
        validate_cards([Card("a", "b", fields=fields + fields[:1])])
    with pytest.raises(ValueError):
        validate_cards([Card("a", "b", author=CardAuthor("a" * 257))])
    validate_cards([Card("", "x" * 3000), Card("", "x" * 3000)])
    validate_cards([Card("", "x" * 3000), Card("", "x" * 2980)], nonce=True)
    with pytest.raises(ValueError):
        validate_cards([Card("", "x" * 3000), Card("", "x" * 2981)], nonce=True)
    with pytest.raises(ValueError):
        validate_cards([Card("", "")] * 11)


async def test_batches_reserve_nonce_space():
    sink = SimpleNamespace(send=AsyncMock(return_value=SendResult(SendStatus.SENT, 1)))
    ledger = SimpleNamespace(
        get=AsyncMock(return_value=None), begin=AsyncMock(), confirm=AsyncMock()
    )
    view = SimpleNamespace(
        card=lambda item: Card("", "x" * item), header=lambda *_: "", identity=str
    )
    await BatchPublisher(sink, ledger=ledger).publish(
        1, "games", [3000, 2980, 1], view, AsyncMock()
    )
    assert [len(call.args[3]) for call in sink.send.await_args_list] == [2, 1]
