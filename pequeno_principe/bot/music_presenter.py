"""Pure cards for the music queue and playback panel."""

import re

from pequeno_principe.bot.card_theme import STYLES, standard_footer, truncate
from pequeno_principe.domain.achievements import Rarity
from pequeno_principe.domain.cards import Card
from pequeno_principe.domain.music_queue import LoopMode


def _text(value: str, limit: int) -> str:
    escaped = re.sub(r"([\\`*_{}\[\]()~>|])", r"\\\1", value[:limit])
    return truncate(escaped, limit) or "—"


def time_text(seconds):
    if seconds is None:
        return "--:--"
    seconds = max(0, int(seconds))
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def progress_bar(position, duration):
    ratio = min(1, max(0, position / duration)) if duration and duration > 0 else 0
    index = min(11, int(ratio * 11))
    return "━" * index + "●" + "─" * (11 - index)


def queue_card(tracks, page: int) -> Card:
    count = len(tracks)
    pages = max(1, (count + 9) // 10)
    page = max(0, min(page, pages - 1))
    common = dict(color=STYLES[Rarity.RARE].color, footer=standard_footer("Música"))
    if not count:
        return Card(
            title="Fila vazia", description="Use `/tocar` para adicionar uma faixa.", **common
        )
    lines = []
    for index, track in enumerate(tracks[page * 10 : page * 10 + 10], page * 10 + 1):
        line = f"`{index:02}` {'🎲 ' if track.radio_seed_title else ''}{_text(track.title, 48)}"
        artist = getattr(track, "artist", "")
        duration = getattr(track, "duration", None)
        if artist:
            line += f" — {_text(artist, 20)}"
        if duration is not None:
            line += f" · {time_text(duration)}"
        lines.append(line)
    return Card(
        title=f"Fila · página {page + 1} de {pages}",
        description=f"{count} {'faixa aguardando' if count == 1 else 'faixas aguardando'}",
        fields=(("A seguir", "\n".join(lines), False),),
        **common,
    )


def panel_card(snapshot) -> Card:
    reasons = {
        "sem referência": (
            "Aguardando um pedido do YouTube: toque uma música do YouTube para usar de base."
        ),
        "falha": (
            "O rádio ficou sem sugestões por falha ao consultar o YouTube; "
            "tente de novo em instantes."
        ),
        "filtradas": "O rádio ficou sem sugestões após os filtros; peça outra música.",
        "sem sugestões": "O rádio ficou sem sugestões. Peça uma música com /tocar.",
    }
    common = dict(color=STYLES[Rarity.RARE].color, footer=standard_footer("Música"))
    if not snapshot or not snapshot.current:
        if snapshot and snapshot.radio_state == "procurando":
            return Card("Rádio", "🎲 O rádio está escolhendo a próxima…", **common)
        if snapshot and snapshot.radio_enabled and snapshot.radio_state in reasons:
            return Card("Rádio", reasons[snapshot.radio_state], **common)
        return Card("Até a próxima", "A fila acabou. Peça outra música com `/tocar`! ✨", **common)
    track = snapshot.current
    title = _text(track.title, 240)
    url = track.url or ""
    safe_url = url.startswith(("https://", "http://")) and not re.search(r"[\s()<>]", url)
    song = f"[{title}]({url})" if safe_url and len(url) <= 1000 else title
    description = f"**{song}**\n{_text(track.artist or 'Artista desconhecido', 200)}\n\n"
    description += f"`{progress_bar(snapshot.position, snapshot.duration)}`\n"
    description += f"`{time_text(snapshot.position)} / {time_text(snapshot.duration)}`"
    if snapshot.radio_enabled and snapshot.radio_state in reasons:
        description += "\n\n" + reasons[snapshot.radio_state]
    state = (
        "⏸ Pausado. A fila fica guardada por até 30 min"
        if snapshot.paused
        else ("Carregando" if snapshot.loading else "Tocando")
    )
    radio = (
        "Desligado"
        if not snapshot.radio_enabled
        else (
            "Em espera: o loop tem prioridade"
            if snapshot.loop != LoopMode.OFF
            else "Aguardando um pedido do YouTube"
            if snapshot.radio_state == "sem referência"
            else "Ligado"
        )
    )
    request = (
        f"🎲 Sugerida pelo rádio (baseada em {_text(track.radio_seed_title, 300)})"
        if track.radio_seed_title
        else f"<@{track.requester_id}>"
        if track.requester_id
        else "Desconhecido"
    )
    upcoming = "\n".join(
        f"`{i}.` {'🎲 ' if item.radio_seed_title else ''}{_text(item.title, 150)}"
        for i, item in enumerate(snapshot.queue[:3], 1)
    )
    if len(snapshot.queue) > 3:
        upcoming += f"\n+{len(snapshot.queue) - 3} na fila"
    thumbnail = track.thumbnail or ""
    return Card(
        title="🎶  Tocando agora",
        description=description,
        fields=(
            ("Estado", state, True),
            ("Volume", f"{snapshot.volume}%", True),
            ("Loop", str(snapshot.loop).capitalize(), True),
            ("Rádio", radio, True),
            ("Sugestão" if track.radio_seed_title else "Pedido por", request, False),
            ("A seguir", upcoming or "A fila está vazia.", False),
        ),
        hero_url=thumbnail if thumbnail.startswith(("https://", "http://")) else None,
        **common,
    )
