"""Pure presentation of community announcements."""

import re
from datetime import datetime

import discord

from pequeno_principe.bot.card_theme import NEUTRAL, VICTORY, standard_footer, truncate
from pequeno_principe.domain.cards import Card, CardAuthor, validate_cards

GOLD = 0xF1C40F
BLUE = 0x3498DB
PINK = 0xE91E63
CYAN = 0x1ABC9C


def safe(text: str) -> str:
    tokens = re.split(r"(<@!?\d+>|<#\d+>|<t:\d+(?::[tTdDfFR])?>|<a?:\w+:\d+>)", text)
    return "".join(
        part if i % 2 else discord.utils.escape_markdown(part) for i, part in enumerate(tokens)
    )


def make_card(title, description, area, color, *, fields=(), author=None, timestamp=None):
    title = truncate(title, 256)
    description = truncate(description, 4096)
    footer = standard_footer(area)
    if author:
        author = CardAuthor(truncate(author.name, 256) or "—", author.icon_url)
    budget = 6000 - len(title) - len(description) - len(footer)
    budget -= len(author.name) if author else 0
    result = []
    for name, value, inline in fields[:25]:
        name = truncate(name, min(256, max(0, budget - 1)))
        value = truncate(value, min(1024, max(0, budget - len(name))))
        if not name or not value:
            break
        result.append((name, value, inline))
        budget -= len(name) + len(value)
    card = Card(
        title,
        description,
        color=color,
        fields=tuple(result),
        footer=footer,
        author=author,
        timestamp=timestamp,
    )
    validate_cards([card])
    return card


def weekly_card(lines, now: datetime):
    fields = []
    for name, value in lines:
        parts = []
        for line in value.splitlines():
            label, sep, rest = line.partition(": ")
            parts.append(f"**{safe(label)}** · {safe(rest)}" if sep else safe(line))
        fields.append((name, "\n".join(parts), False))
    return make_card(
        "Resumo semanal do servidor",
        "Destaques da semana",
        "Resumo semanal",
        GOLD,
        fields=fields,
        timestamp=now,
    )


def clash_card(tournament, users):
    stamp = int(tournament.starts_at.timestamp())
    fields = [("Início", f"<t:{stamp}:F>", True), ("Inscritos", str(len(users)), True)]
    if users:
        mentions = [f"<@{uid}>" for uid in users]
        for count in range(len(mentions), -1, -1):
            shown = " · ".join(mentions[:count])
            if count < len(mentions):
                shown += (" · " if shown else "") + f"e mais {len(mentions) - count}"
            if len(shown) <= 1024:
                break
        fields.append(("Quem já se inscreveu", shown, False))
    return make_card(
        "Clash chegando",
        f"O próximo torneio começa <t:{stamp}:R>.",
        "Clash",
        GOLD,
        fields=fields,
        timestamp=tournament.starts_at,
    )


def birthday_card(name, avatar, gift, now):
    name = safe(name)
    return make_card(
        f"🎂 Feliz aniversário, {name}!",
        "A turma te deseja um dia incrível.",
        "Aniversários",
        PINK,
        fields=[("Presente", f"{gift} moedas", True)],
        author=CardAuthor(name, avatar),
        timestamp=now,
    )


def welcome_card(name, avatar, help_command, guide_channel, now):
    name = safe(name)
    hint = f"Use {help_command}"
    hint += (
        f" ou veja o guia em <#{guide_channel}>."
        if guide_channel
        else " para conhecer os comandos."
    )
    return make_card(
        f"Boas-vindas, {name}!",
        "Que bom ter você no servidor.",
        "Boas-vindas",
        BLUE,
        fields=[("Comece por aqui", hint, False)],
        author=CardAuthor(name, avatar),
        timestamp=now,
    )


def event_card(event, responses, status=None):
    stamp = int(event.starts_at.timestamp())
    description = event.description
    color = BLUE
    if status == "started":
        description = "O evento começou!" + (f"\n\n{description}" if description else "")
        color = VICTORY
    elif status == "cancelled":
        description = "O evento foi cancelado." + (f"\n\n{description}" if description else "")
        color = NEUTRAL
    fields = [("Início", f"<t:{stamp}:F> · <t:{stamp}:R>", False)]
    for key, label in (("vou", "Vou"), ("talvez", "Talvez"), ("nao", "Não")):
        users = responses[key]
        shown = " · ".join(f"<@{uid}>" for uid in users[:20]) or "Ninguém ainda"
        if len(users) > 20:
            shown += f" e mais {len(users) - 20}"
        fields.append((f"{label} · {len(users)}", shown, True))
    return make_card(
        event.name, description, "Eventos", color, fields=fields, timestamp=event.starts_at
    )


def event_notice_card(event):
    stamp = int(event.starts_at.timestamp())
    return make_card(
        f"{safe(event.name)} começa em breve",
        f"O evento começa <t:{stamp}:R>.",
        "Eventos",
        BLUE,
        fields=[("Início", f"<t:{stamp}:F>", False)],
        timestamp=event.starts_at,
    )


def reminder_card(text, timestamp):
    return make_card("Seu lembrete chegou ⏰", text, "Lembretes", CYAN, timestamp=timestamp)
