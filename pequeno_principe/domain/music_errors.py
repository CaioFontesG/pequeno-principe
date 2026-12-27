class MusicError(Exception):
    """Erro de música que pode ser apresentado ao usuário."""


class YouTubeAuthRequired(MusicError):
    """O YouTube exige autenticação para continuar."""
