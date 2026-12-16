import unicodedata
from dataclasses import dataclass
from typing import Literal

STORE_URLS = {
    "steam": "https://store.steampowered.com/specials",
    "xbox": "https://www.xbox.com/pt-BR/games/browse",
}


@dataclass(frozen=True, slots=True)
class Deal:
    platform: Literal["steam", "xbox"]
    product_id: str
    name: str
    list_price: int
    price: int
    discount: int
    url: str
    ends_at: int | None = None
    cover_url: str | None = None


def top_deals(deals, limit=10):
    ordered = sorted(deals, key=lambda deal: (-deal.discount, deal.name.casefold()))
    unique = {}
    for deal in ordered:
        unique.setdefault(deal.product_id, deal)
    return list(unique.values())[:limit]


def renewed(current_ids, previous_ids) -> bool:
    current = set(current_ids)
    return bool(current) and (
        previous_ids is None or len(current - set(previous_ids)) * 2 >= len(current)
    )


_SUFFIXES = sorted(
    (
        "standard edition",
        "deluxe edition",
        "ultimate edition",
        "complete edition",
        "definitive edition",
        "gold edition",
        "premium edition",
        "edicao padrao",
        "edicao deluxe",
        "edicao definitiva",
        "edicao completa",
        "edicao suprema",
        "game of the year edition",
        "goty",
        "goty edition",
        "xbox series x s",
        "xbox series x",
        "xbox one",
        "windows edition",
        "for windows",
        "pc",
    ),
    key=len,
    reverse=True,
)


def title_key(name: str) -> str:
    text = unicodedata.normalize("NFKD", name.casefold().translate(str.maketrans("", "", "™®©")))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = " ".join("".join(c if c.isalnum() else " " for c in text).split())
    while text:
        suffix = next((s for s in _SUFFIXES if text.endswith(" " + s)), None)
        if suffix is None:
            break
        text = text[: -len(suffix)].strip()
    return text


def match_deal(followed_name: str, deals) -> Deal | None:
    exact = " ".join(followed_name.casefold().split())
    key = title_key(followed_name)
    candidates = [d for d in deals if " ".join(d.name.casefold().split()) == exact]
    if not candidates and key:
        candidates = [d for d in deals if title_key(d.name) == key]
    return max(candidates, key=lambda d: d.discount, default=None)
