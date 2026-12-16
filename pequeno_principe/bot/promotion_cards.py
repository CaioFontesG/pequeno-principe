from contextlib import suppress
from dataclasses import replace

from pequeno_principe.bot import card_theme
from pequeno_principe.bot.game_cards import game_card
from pequeno_principe.domain.cards import CardAuthor
from pequeno_principe.domain.game_stats import Queue
from pequeno_principe.ports.rank_emblems import RankEmblems

TIER_NAMES = {
    "IRON": "Ferro",
    "BRONZE": "Bronze",
    "SILVER": "Prata",
    "GOLD": "Ouro",
    "PLATINUM": "Platina",
    "EMERALD": "Esmeralda",
    "DIAMOND": "Diamante",
    "MASTER": "Mestre",
    "GRANDMASTER": "Grão-Mestre",
    "CHALLENGER": "Desafiante",
    "GRAY": "Cinza",
    "GREEN": "Verde",
    "BLUE": "Azul",
    "PURPLE": "Roxo",
    "ORANGE": "Laranja",
}
QUEUE_NAMES = {
    Queue.RANKED_SOLO_5x5: "Solo/Duo",
    Queue.RANKED_FLEX_SR: "Flex",
    Queue.RANKED_TFT: "Ranqueada de TFT",
    Queue.RANKED_TFT_DOUBLE_UP: "Duplas",
    Queue.RANKED_TFT_TURBO: "Hiperrenovação",
}


def rank_name(rank):
    tier = TIER_NAMES.get(rank.tier.value, rank.tier.value)
    return f"{tier} {rank.division}" if getattr(rank, "division", None) else tier


def promotion_card(policy, promotion, game, amount, emblems: RankEmblems | None):
    after = rank_name(promotion.after)
    title = f"Promoção a {after}"
    description = QUEUE_NAMES.get(promotion.queue, "Ranqueada")
    fields = [
        card_theme.short_field("Elo anterior", rank_name(promotion.before)),
        card_theme.short_field("Novo elo", after),
    ]
    if amount > 0:
        fields.append(card_theme.short_field("Recompensa", f"+{amount} moedas"))
    image = None
    if emblems is not None:
        with suppress(Exception):
            image = emblems.resolve(game, promotion.after.tier.value)
    base = game_card(policy, promotion, promotion.link.user_id, title, description)
    return replace(
        base,
        color=card_theme.RANK_COLORS.get(promotion.after.tier.value, base.color),
        image_url=image,
        fields=tuple(fields),
        author=CardAuthor(promotion.link.name[:256] or "Jogador"),
        footer=card_theme.standard_footer("LoL" if game == "lol" else "TFT"),
    )
