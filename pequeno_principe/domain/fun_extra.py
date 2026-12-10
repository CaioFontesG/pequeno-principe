import re
import unicodedata


def normalize(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )


def matches(trigger: str, content: str) -> bool:
    return bool(
        re.search(r"(?<!\w)" + re.escape(normalize(trigger)) + r"(?!\w)", normalize(content))
    )


def valid_quote(text: str) -> bool:
    text = text.strip()
    return 20 <= len(text) <= 300 and not re.search(
        r"\b(?:https?://|www\.|discord\.gg/)|\b\S+\.\S{2,}|<[@#:]|@everyone|@here",
        text,
        re.I,
    )
