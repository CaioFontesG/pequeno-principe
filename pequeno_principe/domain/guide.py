"""Pure guide layout and category selection rules."""

import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field


class GuideError(Exception):
    pass


def category_words(name: str) -> list[str]:
    text = "".join(
        c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)
    ).casefold()
    return "".join(c if c.isalnum() else " " for c in text).split()


def find_info_category(categories):
    matches = [(category, category_words(category.name)) for category in categories]
    return next((c for c, words in matches if words == ["info"]), None) or next(
        (c for c, words in matches if "info" in words), None
    )


@dataclass(frozen=True)
class GuideField:
    name: str
    value: str
    inline: bool = False


@dataclass(frozen=True)
class GuideEmbed:
    title: str
    description: str
    color: int | None = None
    fields: tuple[GuideField, ...] = ()
    footer: str = ""

    @property
    def size(self) -> int:
        return (
            len(self.title)
            + len(self.description)
            + len(self.footer)
            + sum(len(f.name) + len(f.value) for f in self.fields)
        )


@dataclass(frozen=True)
class GuidePage:
    key: str
    title: str
    embeds: list[GuideEmbed] = field(default_factory=list)
    summary: str = "Conheça os comandos desta área."


def render_guide_embed(item, embed_factory):
    result = embed_factory(item.description, title=item.title, color=item.color, footer=item.footer)
    for guide_field in item.fields:
        result.add_field(name=guide_field.name, value=guide_field.value, inline=guide_field.inline)
    return result


def group_embeds[T](
    items: Iterable[GuideEmbed], render: Callable[[GuideEmbed], T]
) -> Iterator[list[T]]:
    group: list[T] = []
    size = 0
    for item in items:
        if group and (len(group) == 10 or size + item.size > 6000):
            yield group
            group, size = [], 0
        group.append(render(item))
        size += item.size
    if group:
        yield group


def _chunks(text: str, limit: int) -> list[str]:
    """Split only at line boundaries; an indivisible line cannot be represented."""
    result = []
    current = ""
    for line in text.split("\n"):
        if len(line) > limit:
            raise ValueError("Linha do guia longa demais")
        candidate = current + "\n" + line if current else line
        if len(candidate) > limit:
            result.append(current)
            current = line
        else:
            current = candidate
    if current:
        result.append(current)
    return result


def paginate(areas: list[GuidePage]) -> list[GuidePage]:
    """Enforce per-embed and per-message limits, keeping each area separate."""
    pages = []
    for area in areas:
        packed: list[GuideEmbed] = []
        for source in area.embeds:
            if not source.title or len(source.title) > 256 or len(source.footer) > 2048:
                raise ValueError("Título ou rodapé do guia inválido")
            budget = 6000 - len(source.title) - len(source.footer)
            if budget < 1:
                raise ValueError("Rodapé do guia longo demais")
            descriptions = _chunks(source.description, min(4096, budget)) or [""]
            parts = [
                GuideEmbed(source.title, d, source.color, (), source.footer) for d in descriptions
            ]
            for f in source.fields:
                if not f.name or len(f.name) > 256 or not f.value:
                    raise ValueError("Campo do guia inválido")
                continuation = f.name[: 256 - len(" (continuação)")] + " (continuação)"
                limit = min(1024, budget - max(len(f.name), len(continuation)))
                if limit < 1:
                    raise ValueError("Campo do guia longo demais")
                for i, value in enumerate(_chunks(f.value, limit)):
                    item = GuideField(f.name if i == 0 else continuation, value, f.inline)
                    last = parts[-1]
                    if (
                        len(last.fields) == 25
                        or last.size + len(item.name) + len(item.value) > 6000
                    ):
                        parts.append(GuideEmbed(source.title, "", source.color, (), source.footer))
                        last = parts[-1]
                    parts[-1] = GuideEmbed(
                        last.title, last.description, last.color, (*last.fields, item), last.footer
                    )
            packed.extend(parts)
        for group in group_embeds(packed, lambda item: item):
            pages.append(GuidePage(area.key, area.title, group, area.summary))
    return pages


def index_page(pages: list[GuidePage], links: dict[str, str] | None = None) -> GuideEmbed:
    lines = [
        "Bem-vindo ao Pequeno Príncipe!",
        "Descubra o que posso fazer no servidor.",
        "Escolha uma área para começar:",
        "",
    ]
    seen = set()
    for page in pages:
        if page.key in seen:
            continue
        seen.add(page.key)
        emoji, _, label = page.title.partition(" ")
        title = (
            f"{emoji} [{label}]({links[page.key]})" if links and page.key in links else page.title
        )
        lines.append(f"{title} — {page.summary}")
    return GuideEmbed("O que o Pequeno Príncipe faz", "\n".join(lines))
