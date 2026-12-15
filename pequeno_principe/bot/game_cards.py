from pequeno_principe.bot.achievement_cards import STYLES
from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.cards import Card


def game_card(policy, event, user_id, title, description):
    rarity = policy.rarity(event)
    style = STYLES[rarity]
    legendary = rarity == Rarity.LEGENDARY
    return Card(
        title[:256],
        description[:4096],
        color=style.color,
        standalone=style.standalone,
        content=f"<@{user_id}> conquistou um destaque lendário!" if legendary else None,
        mention_user_ids=(user_id,) if legendary else (),
    )
