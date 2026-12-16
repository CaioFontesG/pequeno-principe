from urllib.parse import urlsplit


def https_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    if any(
        char.isspace() or ord(char) < 32 or 127 <= ord(char) <= 159 or char in '<>"'
        for char in value
    ):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.port is not None and not 0 <= parsed.port <= 65535:
            return None
        return value if parsed.scheme == "https" and parsed.hostname else None
    except ValueError:
        return None
