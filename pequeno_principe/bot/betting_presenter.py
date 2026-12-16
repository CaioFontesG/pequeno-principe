"""Pure presentation of manual and automatic betting markets."""

import re

from pequeno_principe.bot.card_theme import (
    DEALS,
    NEUTRAL,
    VICTORY,
    short_field,
    standard_footer,
    truncate,
)
from pequeno_principe.domain.betting import parimutuel_payout
from pequeno_principe.domain.cards import Card, validate_cards


def _escape(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+.!|>~])", r"\\\1", value)


def bet_card(bet, closes_at: float | None = None) -> Card:
    labels = tuple(_escape(label) for label in (bet.side_a, bet.side_b))
    groups = [
        [(user, amount) for user, (chosen, amount) in bet.stakes.items() if chosen == side]
        for side in (0, 1)
    ]
    pot = sum(amount for _, amount in bet.stakes.values())
    fields = [
        short_field(
            label, f"{sum(amount for _, amount in people)} moedas · {len(people)} pessoa(s)"
        )
        for label, people in zip(labels, groups, strict=True)
    ]
    fields.append(short_field("Pote", f"{pot} moedas"))
    lines = []
    for label, people in zip(labels, groups, strict=True):
        details = ", ".join(f"<@{user}> ({amount})" for user, amount in people[:20])
        if len(people) > 20:
            details += f" e mais {len(people) - 20}"
        lines.append(f"**{label}** · {details or 'Ainda ninguém'}")
    fields.append(("Participações", truncate("\n".join(lines), 1024) or "—", False))
    color = NEUTRAL
    if bet.status == "open":
        color = DEALS
        description = (
            f"Aberta até <t:{int(closes_at)}:t> (<t:{int(closes_at)}:R>)."
            if closes_at is not None
            else "Apostas abertas."
        )
    elif bet.status == "closed":
        description = "Apostas encerradas. Aguardando resultado."
    elif bet.status == "cancelled":
        description = "Aposta cancelada. Os valores foram devolvidos."
    else:
        side = int(bet.status[-1])
        description = f"Resultado · {labels[side]}"
        if not groups[side]:
            description += ". As apostas foram reembolsadas."
        else:
            color = VICTORY
            paid = sum(parimutuel_payout(bet.stakes, side).values())
            fields.append(short_field("Pago aos vencedores", f"{paid} moedas"))
    card = Card(
        title=truncate(f"Aposta #{bet.id} · {_escape(bet.question)}", 256),
        description=truncate(description, 4096),
        color=color,
        fields=tuple(fields),
        footer=standard_footer("Apostas"),
    )
    validate_cards([card])
    return card
