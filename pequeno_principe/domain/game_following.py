import unicodedata

MAX_NAME = 60
MAX_GAMES = 100
MAX_FOLLOWERS = 100
MAX_MESSAGE = 500
COOLDOWN = 600


def normalize_name(name: str) -> tuple[str, str]:
    display = " ".join(name.split())
    if not display or len(display) > MAX_NAME or any(ord(c) < 32 for c in display):
        raise ValueError("Use um nome de jogo com até 60 caracteres.")
    key = "".join(
        c for c in unicodedata.normalize("NFKD", display.casefold()) if not unicodedata.combining(c)
    )
    if not key.strip():
        raise ValueError("Escolha um nome de jogo válido.")
    return key, display
