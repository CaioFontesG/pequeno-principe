from urllib.parse import urlsplit


def https_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    if any(char.isspace() or ord(char) < 32 or 127 <= ord(char) <= 159 for char in value):
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme == "https" and parsed.hostname else None
    except ValueError:
        return None
