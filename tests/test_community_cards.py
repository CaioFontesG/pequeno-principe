from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from pequeno_principe.bot.community_cards import (
    birthday_card,
    clash_card,
    event_card,
    event_notice_card,
    reminder_card,
    weekly_card,
    welcome_card,
)
from pequeno_principe.domain.cards import validate_cards
from pequeno_principe.domain.clash import ClashTournament
from pequeno_principe.services.birthdays import GIFT

NOW = datetime(2026, 12, 15, 12, tzinfo=timezone(timedelta(hours=-3)))


def test_weekly_limits_and_format():
    card = weekly_card([(f"Jogo {i}", "Mais partidas: Jogador") for i in range(30)], NOW)
    assert card.title == "Resumo semanal do servidor"
    assert card.color == 0xF1C40F
    assert card.fields[0] == ("Jogo 0", "**Mais partidas** · Jogador", False)
    assert weekly_card([("Jogo", "Mais partidas: <@1000000000000000000> (1)")], NOW).fields[0][
        1
    ] == ("**Mais partidas** · <@1000000000000000000> (1)")
    assert len(card.fields) == 25
    assert card.footer == "Pequeno Príncipe • Resumo semanal"
    assert card.timestamp == NOW.astimezone(UTC)
    validate_cards([card])
    validate_cards([weekly_card([("x" * 500, "y" * 5000)] * 30, NOW)])


@pytest.mark.parametrize("users", [[], [1, 2]])
def test_clash(users):
    card = clash_card(ClashTournament(1, NOW), users)
    assert card.title == "Clash chegando"
    assert card.color == 0xF1C40F
    assert card.fields[1] == ("Inscritos", str(len(users)), True)
    assert len(card.fields) == (3 if users else 2)
    assert card.footer == "Pequeno Príncipe • Clash"
    assert card.timestamp == NOW.astimezone(UTC)


def test_clash_overflow_preserves_complete_mentions():
    users = list(range(1000000000000000000, 1000000000000000045))
    value = clash_card(ClashTournament(1, NOW), users).fields[2][1]
    parts = value.split(" · ")
    assert len(value) <= 1024
    assert parts[:-1] == [f"<@{uid}>" for uid in users[: len(parts) - 1]]
    assert parts[-1] == f"e mais {len(users) - len(parts) + 1}"


def test_birthday_and_welcome():
    birthday = birthday_card("Luna", None, GIFT, NOW)
    assert birthday.title == "🎂 Feliz aniversário, Luna!"
    assert birthday.color == 0xE91E63
    assert birthday.author.name == "Luna" and birthday.author.icon_url is None
    assert birthday.fields == (("Presente", f"{GIFT} moedas", True),)
    assert birthday.footer == "Pequeno Príncipe • Aniversários"
    assert birthday.timestamp == NOW.astimezone(UTC)
    welcome = welcome_card("Nino", None, "</ajuda:123>", None, NOW)
    assert welcome.title == "Boas-vindas, Nino!"
    assert welcome.color == 0x3498DB
    assert welcome.fields == (
        ("Comece por aqui", "Use </ajuda:123> para conhecer os comandos.", False),
    )
    assert welcome.footer == "Pequeno Príncipe • Boas-vindas"
    assert welcome.timestamp == NOW.astimezone(UTC)
    assert "<#42>" in welcome_card("Nino", None, "/ajuda", 42, NOW).fields[0][1]


@pytest.mark.parametrize(
    "status,color", [(None, 0x3498DB), ("started", 0x2ECC71), ("cancelled", 0x95A5A6)]
)
def test_event_variants(status, color):
    event = SimpleNamespace(name="Jogos", description="Partidas", starts_at=NOW)
    card = event_card(event, {"vou": list(range(23)), "talvez": [], "nao": []}, status)
    assert card.title == "Jogos" and card.color == color
    assert card.fields[1][0] == "Vou · 23"
    assert card.fields[1][1].endswith("e mais 3")
    assert card.fields[2][1] == "Ninguém ainda"
    assert card.footer == "Pequeno Príncipe • Eventos"
    assert card.timestamp == NOW.astimezone(UTC)
    if status == "started":
        assert card.description.startswith("O evento começou!")
    if status == "cancelled":
        assert card.description == "O evento foi cancelado.\n\nPartidas"
    notice = event_notice_card(event)
    assert notice.title == "Jogos começa em breve" and notice.fields[0][0] == "Início"
    assert notice.timestamp == NOW.astimezone(UTC)


def test_reminder_and_untrusted_text():
    text = "**texto** https://example.com/a_b <#123> <t:123:R> [texto](https://example.com) <@2>"
    card = reminder_card(text, NOW)
    assert card.title == "Seu lembrete chegou ⏰" and card.color == 0x1ABC9C
    assert card.footer == "Pequeno Príncipe • Lembretes"
    assert card.timestamp == NOW.astimezone(UTC)
    assert card.description == text
    event = SimpleNamespace(name=text, description=text, starts_at=NOW)
    assert event_card(event, {"vou": [], "talvez": [], "nao": []}).title == text
    assert event_card(event, {"vou": [], "talvez": [], "nao": []}).description == text
    tokens = "<@123> <@!123> <#123> <t:123:R> <a:wave:123>"
    assert (
        tokens in event_notice_card(SimpleNamespace(name=f"**oi** {tokens}", starts_at=NOW)).title
    )
    assert r"\*\*oi\*\*" in birthday_card("**oi**", None, GIFT, NOW).title
    validate_cards([birthday_card("a" * 10000, None, GIFT, NOW)])
