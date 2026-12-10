import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class ShopItem:
    code: str
    name: str
    price: int
    description: str


def validate_color(value: str) -> str:
    if not re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        raise ValueError("Use uma cor hexadecimal com 6 dígitos, por exemplo #FFAA00.")
    return "#" + value.lstrip("#").upper()


def normalize_name(value: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c)
    )


def validate_role_name(value: str) -> str:
    value = value.strip()
    normalized = normalize_name(value)
    if (
        not 1 <= len(value) <= 32
        or "@" in value
        or "everyone" in normalized
        or "here" in normalized
    ):
        raise ValueError("Escolha um nome de 1 a 32 caracteres, sem @, everyone ou here.")
    return value


def validate_nickname(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 32 or "@" in value:
        raise ValueError("Escolha um apelido de 1 a 32 caracteres, sem menções.")
    return value


ITEMS = {
    "apelido": ShopItem(
        "apelido", "Apelido por 24 horas", 500, "Escolha um apelido temporário para alguém."
    ),
    "cor": ShopItem("cor", "Cargo de cor", 500, "Escolha uma cor hexadecimal para seu cargo."),
    "titulo": ShopItem("titulo", "Cargo de título", 500, "Escolha um nome para seu cargo."),
}
