from datetime import UTC, datetime, timedelta, timezone

import pytest

from pequeno_principe.bot import responses
from pequeno_principe.domain.cards import Card, CardAuthor


def test_card_size_and_utc_timestamp():
    timestamp = datetime(2026, 1, 1, 12, tzinfo=timezone(timedelta(hours=-3)))
    card = Card(
        "Título",
        "Texto",
        footer="Rodapé",
        author=CardAuthor("Luna"),
        timestamp=timestamp,
        fields=(("Nome", "Valor", True),),
    )
    assert card.size == sum(map(len, ("Título", "Texto", "Rodapé", "Luna", "Nome", "Valor")))
    assert card.timestamp == datetime(2026, 1, 1, 15, tzinfo=UTC)
    assert card.timestamp.tzinfo is UTC
    with pytest.raises(ValueError, match="timezone-aware"):
        Card("Título", "Texto", timestamp=datetime(2026, 1, 1))


def test_render_card_with_fake_embed(monkeypatch):
    class FakeEmbed:
        def __init__(self, **kwargs):
            self.options = kwargs
            self.calls = []
            self.timestamp = None

        def __getattr__(self, name):
            def record(**kwargs):
                self.calls.append((name, kwargs))

            return record

    monkeypatch.setattr(responses.discord, "Embed", FakeEmbed)
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    card = Card(
        "Título",
        "Texto",
        "https://example.com/thumb",
        123,
        "https://example.com/hero",
        (("Campo", "Valor", True),),
        footer="Rodapé",
        author=CardAuthor("Luna", "https://example.com/icon"),
        timestamp=timestamp,
    )
    rendered = responses.render_card(card)
    assert rendered.options == {"title": "Título", "description": "Texto", "color": 123}
    assert rendered.calls == [
        ("set_footer", {"text": "Rodapé"}),
        ("set_thumbnail", {"url": "https://example.com/thumb"}),
        ("set_image", {"url": "https://example.com/hero"}),
        ("set_author", {"name": "Luna", "icon_url": "https://example.com/icon"}),
        ("add_field", {"name": "Campo", "value": "Valor", "inline": True}),
    ]
    assert rendered.timestamp == timestamp
    empty = responses.render_card(Card("Título", "Texto", author=CardAuthor("Luna")))
    assert empty.calls == [("set_author", {"name": "Luna", "icon_url": None})]
    assert empty.timestamp is None
