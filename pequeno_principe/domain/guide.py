"""Pure guide formatting and category selection rules."""

import unicodedata
from dataclasses import dataclass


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
class GuideEmbed:
    title: str
    description: str

    @property
    def size(self) -> int:
        return len(self.title) + len(self.description)


def paginate(areas: list[tuple[str, list[str]]]) -> list[list[GuideEmbed]]:
    """Pack complete lines into embeds and messages within Discord limits."""
    embeds = []
    for title, lines in areas:
        if not title or len(title) > 256:
            raise ValueError("Título do guia inválido")
        current: list[str] = []
        for line in lines:
            if len(line) > 4096 or len(title) + len(line) > 6000:
                raise ValueError("Linha do guia longa demais")
            candidate = "\n".join([*current, line])
            if len(candidate) > 4096:
                embeds.append(GuideEmbed(title, "\n".join(current)))
                current = [line]
            else:
                current.append(line)
        if current:
            embeds.append(GuideEmbed(title, "\n".join(current)))
    messages: list[list[GuideEmbed]] = []
    for item in embeds:
        if (
            not messages
            or len(messages[-1]) == 10
            or sum(e.size for e in messages[-1]) + item.size > 6000
        ):
            messages.append([])
        messages[-1].append(item)
    return messages
