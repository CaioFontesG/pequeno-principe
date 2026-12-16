"""Pure presentation of economy command results."""

from datetime import datetime

from pequeno_principe.bot.card_theme import (
    NEUTRAL,
    progress_bar,
    short_field,
    standard_footer,
    truncate,
)
from pequeno_principe.domain.cards import Card, CardAuthor
from pequeno_principe.domain.economy import DAILY_BONUS_DAYS, daily_reward, level


def daily_card(
    name: str, avatar: str | None, claimed: bool, streak: int, amount: int, now: datetime
) -> Card:
    maximum = DAILY_BONUS_DAYS + 1
    capped = streak >= maximum
    description = (
        f"Você ganhou **{amount} moedas**."
        if claimed
        else "Volte amanhã para continuar a sequência."
    )
    if claimed and capped:
        description += " Você atingiu o bônus máximo!"
    return Card(
        title="Recompensa diária resgatada" if claimed else "Recompensa de hoje já resgatada",
        description=description,
        color=None if claimed else NEUTRAL,
        fields=(
            short_field(
                "Sequência", f"{streak} dia(s) · `{progress_bar(streak, maximum, width=maximum)}`"
            ),
            short_field("Próximo resgate", f"{daily_reward(streak + 1)} moedas"),
        ),
        author=CardAuthor(name[:256] or "Membro", avatar),
        footer=standard_footer("Economia"),
        timestamp=now,
    )


def profile_card(
    name: str, avatar: str | None, xp: int, balance: int, streak: int, now: datetime
) -> Card:
    current_level = level(xp)
    start, end = 100 * current_level**2, 100 * (current_level + 1) ** 2
    progress = max(0, xp - start)
    percent = min(100, progress * 100 // (end - start))
    return Card(
        title=truncate(f"Perfil de {name}", 256),
        description=(
            f"Nível {current_level} · `{progress_bar(progress, end - start)}` "
            f"{percent}% até o nível {current_level + 1}"
        ),
        fields=(
            short_field("XP", f"{xp:,}".replace(",", ".")),
            short_field("Saldo", f"{balance:,}".replace(",", ".") + " moedas"),
            short_field("Sequência diária", f"{streak} dia(s)"),
            ("Como ganhar moedas", "Use `/saldo` para ver as regras de recompensa.", False),
        ),
        author=CardAuthor(name[:256] or "Membro", avatar),
        footer=standard_footer("Economia"),
        timestamp=now,
    )
