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


async def test_warning_then_generic_failure_is_per_extraction():
    class WarningYDL(FakeYDL):
        def extract_info(self, query, **kwargs):
            if "blocked" in query:
                self.logger.warning(
                    "[youtube] The provided YouTube account cookies are no longer valid. "
                    "SECRET_VALUE"
                )
            raise RuntimeError("network error")

    resolver = YTDLPResolver(factory=WarningYDL)
    import asyncio

    results = await asyncio.gather(
        resolver.extract("blocked"), resolver.extract("normal"), return_exceptions=True
    )
    assert isinstance(results[0], YouTubeAuthRequired)
    assert type(results[1]) is MusicError


async def test_query_containing_auth_phrase_does_not_classify_network_error():
    class NetworkYDL(FakeYDL):
        def extract_info(self, query, **kwargs):
            raise RuntimeError(f"ERROR: [youtube:search] {query}: network error")

    with pytest.raises(MusicError) as caught:
        await YTDLPResolver(factory=NetworkYDL).search("invalid cookies")
    assert type(caught.value) is MusicError


async def test_download_preserves_size_limit_error(tmp_path):
    class LargeYDL(FakeYDL):
        def __init__(self, options):
            self.hook = options["progress_hooks"][0]

        def download(self, urls):
            self.hook({"downloaded_bytes": 11})

    cache = SimpleNamespace(
        lookup=AsyncMock(return_value=None),
        destination=lambda track: tmp_path / "audio",
        reserve=AsyncMock(return_value=True),
        release=AsyncMock(),
    )
    loader = DownloadTrackLoader(cache, None, max_size=10, factory=LargeYDL)
    with pytest.raises(MusicError, match="tamanho máximo"):
        await loader.load(Track("title", "https://youtu.be/abc", 1, "youtube", "abc"))


async def test_download_warning_then_generic_failure(tmp_path):
    class WarningYDL(FakeYDL):
        def download(self, urls):
            self.logger.warning(
                "[youtube] The provided YouTube account cookies are no longer valid."
            )
            raise RuntimeError("network error")

    cache = SimpleNamespace(
        lookup=AsyncMock(return_value=None),
        destination=lambda track: tmp_path / "audio",
        reserve=AsyncMock(return_value=True),
        release=AsyncMock(),
    )
    loader = DownloadTrackLoader(cache, None, factory=WarningYDL)
    with pytest.raises(YouTubeAuthRequired):
        await loader.load(Track("title", "https://youtu.be/abc", 1, "youtube", "abc"))


async def test_radio_auth_error_is_silent():
    cog = object.__new__(Music)
    channel = SimpleNamespace(send=AsyncMock())
    cog.channels = {1: channel}
    await cog.error(1, SimpleNamespace(radio_seed_title="seed"), YouTubeAuthRequired())
    channel.send.assert_not_awaited()
