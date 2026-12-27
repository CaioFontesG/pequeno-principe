from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pequeno_principe.bot.features.music import Music
from pequeno_principe.domain.music_errors import MusicError, YouTubeAuthRequired
from pequeno_principe.domain.music_queue import Track
from pequeno_principe.infra.music_loaders import DownloadTrackLoader
from pequeno_principe.infra.music_ytdlp import YTDLPResolver, classify_ytdlp_error


@pytest.mark.parametrize(
    "message",
    [
        "Sign in to confirm you're not a bot",
        "SIGN IN TO CONFIRM YOU ARE NOT A BOT",
        "Cookies are no longer valid",
        "Invalid cookies",
        "Cookies are invalid",
    ],
)
def test_auth_patterns(message):
    assert isinstance(classify_ytdlp_error(Exception(message)), YouTubeAuthRequired)


@pytest.mark.parametrize("message", ["Sign in to confirm your age", "network error"])
def test_unrelated_errors_are_generic(message):
    assert type(classify_ytdlp_error(Exception(message))) is MusicError


class FakeYDL:
    def __init__(self, options):
        self.logger = options["logger"]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def extract_info(self, *args, **kwargs):
        self.logger.error("SECRET_VALUE")
        raise RuntimeError("Sign in to confirm you're not a bot SECRET_VALUE")

    def download(self, urls):
        self.logger.error("SECRET_VALUE")
        raise RuntimeError("Cookies are no longer valid SECRET_VALUE")


async def test_resolver_classifies_without_exposing_error(caplog):
    resolver = YTDLPResolver(factory=FakeYDL)
    with pytest.raises(YouTubeAuthRequired) as caught:
        await resolver.resolve("uma música", 1)
    assert "SECRET_VALUE" not in str(caught.value)
    assert "SECRET_VALUE" not in caplog.text


async def test_download_classifies_without_exposing_error(tmp_path, caplog):
    cache = SimpleNamespace(
        lookup=AsyncMock(return_value=None),
        destination=lambda track: tmp_path / "audio",
        reserve=AsyncMock(return_value=True),
        release=AsyncMock(),
    )
    loader = DownloadTrackLoader(cache, None, factory=FakeYDL)
    track = Track("title", "https://youtu.be/abc", 1, "youtube", "abc")
    with pytest.raises(YouTubeAuthRequired) as caught:
        await loader.load(track)
    assert "SECRET_VALUE" not in str(caught.value)
    assert "SECRET_VALUE" not in caplog.text


async def test_play_displays_auth_card():
    cog = object.__new__(Music)
    cog.voice_check = AsyncMock()
    cog._play = AsyncMock(side_effect=YouTubeAuthRequired())
    interaction = SimpleNamespace(
        response=SimpleNamespace(defer=AsyncMock()), edit_original_response=AsyncMock()
    )
    await Music.play.callback(cog, interaction, "busca")
    card = interaction.edit_original_response.await_args.kwargs["embed"]
    assert "Avise o administrador" in card.description


async def test_play_displays_generic_message_for_other_errors():
    cog = object.__new__(Music)
    cog.voice_check = AsyncMock()
    cog._play = AsyncMock(side_effect=MusicError("Não foi possível buscar esta música."))
    interaction = SimpleNamespace(
        response=SimpleNamespace(defer=AsyncMock()), edit_original_response=AsyncMock()
    )
    await Music.play.callback(cog, interaction, "busca")
    card = interaction.edit_original_response.await_args.kwargs["embed"]
    assert "Não foi possível buscar" in card.description
    assert "Avise o administrador" not in card.description


async def test_queue_playback_displays_auth_card_without_logging_secret(caplog):
    cog = object.__new__(Music)
    channel = SimpleNamespace(send=AsyncMock())
    cog.channels = {1: channel}
    await cog.error(1, None, YouTubeAuthRequired("SECRET_VALUE"))
    card = channel.send.await_args.kwargs["embed"]
    assert "Avise o administrador" in card.description
    assert "SECRET_VALUE" not in card.description
    assert "SECRET_VALUE" not in caplog.text
