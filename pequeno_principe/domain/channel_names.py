import unicodedata


def normalize_channel_name(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    return "".join(char for char in decomposed if char.isalnum())


def choose_announcements_channel(channels):
    candidates = [
        channel for channel in channels if "anuncios" in normalize_channel_name(channel.name)
    ]
    return min(
        candidates,
        key=lambda channel: (
            normalize_channel_name(channel.name) != "anuncios",
            normalize_channel_name(channel.name),
            channel.id,
        ),
        default=None,
    )
