"""Filas de LoL: classificação de ranking e elegibilidade de jogadas.

Fonte: https://static.developer.riotgames.com/docs/lol/queues.json
Filas desconhecidas são aceitas para contemplar novos modos. A lista de exclusão
inclui custom/prática (0), tutoriais e filas contra bots, inclusive antigas.
"""

from pequeno_principe.domain.game_stats import Queue

RANKED_QUEUES = {420: Queue.RANKED_SOLO_5x5, 440: Queue.RANKED_FLEX_SR}
NON_PLAY_QUEUES = frozenset(
    {
        0,
        7,
        25,
        31,
        32,
        33,
        52,
        67,
        83,
        91,
        92,
        93,
        800,
        810,
        820,
        830,
        840,
        850,
        870,
        880,
        890,
        950,
        960,
        1110,
        1111,
        2000,
        2010,
        2020,
    }
)
QUEUE_NAMES = {
    420: "Solo/Duo",
    440: "Flex",
    400: "Normal Draft",
    430: "Normal Blind",
    450: "ARAM",
    480: "Swiftplay",
    490: "Quickplay",
    700: "Clash",
    720: "ARAM Clash",
    900: "ARURF",
    1900: "URF",
    1700: "Arena",
    1710: "Arena",
    1020: "Todos por Um",
    1300: "Nexus Blitz",
    1400: "Feitiço Supremo",
    2400: "ARAM: Caos",
}


def play_queue(queue_id: int | None) -> bool:
    return queue_id is not None and queue_id not in NON_PLAY_QUEUES


def queue_name(queue_id: int | None, game_mode: str | None) -> str:
    return QUEUE_NAMES.get(queue_id) or game_mode or "Partida"
