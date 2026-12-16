from dataclasses import replace

from pequeno_principe.bot.features.music import QueueView
from pequeno_principe.bot.music_presenter import panel_card, queue_card
from pequeno_principe.domain.cards import validate_cards
from pequeno_principe.domain.music_queue import LoopMode, Track
from pequeno_principe.services.music_player import PlayerSnapshot


def test_queue_empty_and_paginated_with_missing_duration():
    assert queue_card((), 0).title == "Fila vazia"
    tracks = tuple(
        Track("*" * 10000, "", 123, artist="a" * 10000, duration=None, radio_seed_title="base")
        for _ in range(12)
    )
    first = queue_card(tracks, 0)
    last = queue_card(tracks, 1)
    validate_cards([first, last])
    assert first.title == "Fila · página 1 de 2"
    assert first.description == "12 faixas aguardando"
    assert "`10` 🎲" in first.fields[0][1]
    assert "`11` 🎲" in last.fields[0][1]
    assert "--:--" not in first.fields[0][1]
    view = QueueView(tracks, 1)
    assert view.page_embed().title == first.title


def test_panel_requester_thumbnail_and_missing_data():
    track = Track("Faixa", "", 123, duration=None, thumbnail="https://example.com/cover")
    snapshot = PlayerSnapshot(track, 30, None, (), LoopMode.OFF, 50, False, False)
    card = panel_card(snapshot)
    validate_cards([card])
    assert card.hero_url == track.thumbnail
    assert ("Pedido por", "<@123>", False) in card.fields
    assert "0:30 / --:--" in card.description
    assert panel_card(replace(snapshot, current=replace(track, thumbnail=""))).hero_url is None
