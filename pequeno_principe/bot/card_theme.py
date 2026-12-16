"""Shared, presentation-independent building blocks for game cards."""

import re
from dataclasses import dataclass

from pequeno_principe.domain.achievements import Rarity


@dataclass(frozen=True, slots=True)
class CardStyle:
    color: int | None = None
    standalone: bool = False
    image: str = "thumbnail"


STYLES = {
    Rarity.COMMON: CardStyle(),
    Rarity.UNCOMMON: CardStyle(color=0x3498DB),
    Rarity.RARE: CardStyle(color=0x9B59B6, standalone=True, image="hero"),
    Rarity.LEGENDARY: CardStyle(color=0xF1C40F, standalone=True, image="cover"),
}

VICTORY = 0x2ECC71
DEFEAT = 0xE74C3C
NEUTRAL = 0x95A5A6
DEALS = 0x3498DB
GAME_PASS = 0x107C10
TOP_FOUR = 0x3498DB
WARNING = 0xE67E22
ERROR = 0xE74C3C
RANK_COLORS = {
    "IRON": 0x6D6D6D,
    "BRONZE": 0xAD734C,
    "SILVER": 0xA8B8C0,
    "GOLD": 0xF1C40F,
    "PLATINUM": 0x4EAAA4,
    "EMERALD": 0x2ECC71,
    "DIAMOND": 0x6994DE,
    "MASTER": 0x9B59B6,
    "GRANDMASTER": 0xE74C3C,
    "CHALLENGER": 0xF1C40F,
    "GRAY": 0x95A5A6,
    "GREEN": 0x2ECC71,
    "BLUE": 0x3498DB,
    "PURPLE": 0x9B59B6,
    "ORANGE": 0xE67E22,
}


def encode_nonce(footer: str | None, nonce: str) -> str:
    footer = footer or ""
    marker = (" · " if footer else "") + "#" + nonce[:6]
    return footer[: 2048 - len(marker)] + marker


def standard_footer(game: str, nonce: str | None = None) -> str:
    footer = f"Pequeno Príncipe • {game}"[:2048]
    return encode_nonce(footer, nonce) if nonce else footer


def short_field(name: str, value: str) -> tuple[str, str, bool]:
    return (truncate(name, 256) or "—", truncate(value, 1024) or "—", True)


def progress_bar(current: int, maximum: int, *, width: int = 10) -> str:
    if maximum <= 0 or width <= 0:
        raise ValueError("maximum and width must be positive")
    filled = min(width, max(0, current) * width // maximum)
    return "■" * filled + "□" * (width - filled)


def truncate(text: str, limit: int) -> str:
    """Cut at a safe boundary, keeping complete Markdown constructs together."""
    if limit < 0:
        raise ValueError("limit must be non-negative")
    if len(text) <= limit:
        return text
    # Links, timestamps, code and paired emphasis are indivisible. Unclosed
    # markup is also withheld instead of emitting a broken construct.
    token = re.compile(
        r"\\.|<[^>]*>|```[\s\S]*?```|"
        r"`[^`\n]*`|\*\*\*[^*\n]+\*\*\*|___[^_\n]+___|"
        r"\*\*[^*\n]+\*\*|__[^_\n]+__|~~[^\n]*?~~|"
        r"\*[^*\n]+\*|_[^_\n]+_"
    )
    pos = 0
    while pos < min(len(text), limit):
        if text[pos] == "[":
            opening = re.match(r"\[[^\]\n]*\]\(", text[pos:])
            if not opening:
                break
            end = pos + opening.end()
            depth = 1
            while end < len(text) and depth:
                if text[end].isspace():
                    break
                if text[end] == "\\" and end + 1 < len(text):
                    end += 2
                    continue
                depth += (text[end] == "(") - (text[end] == ")")
                end += 1
            if depth or end > limit:
                break
            pos = end
            continue
        match = token.match(text, pos)
        if match:
            if match.end() > limit:
                break
            pos = match.end()
        elif text[pos] in "[<`*_~\\":
            break
        else:
            pos += 1
    return text[:pos]
