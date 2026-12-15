from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Card:
    title: str
    description: str
    image_url: str | None = None
    color: int | None = None
    hero_url: str | None = None
    fields: tuple[tuple[str, str, bool], ...] = ()
    standalone: bool = False
    content: str | None = None
    mention_user_ids: tuple[int, ...] = ()
    footer: str = ""

    @property
    def size(self) -> int:
        return (
            len(self.title)
            + len(self.description)
            + len(self.footer)
            + sum(len(name) + len(value) for name, value, _ in self.fields)
        )
