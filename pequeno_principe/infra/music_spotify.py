import asyncio
import contextlib
import html
import json
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pequeno_principe.domain.music_errors import MusicError
from pequeno_principe.domain.music_links import LinkKind, classify


class _Meta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("property") in {
            "og:title",
            "og:description",
            "music:musician_description",
        }:
            self.values[attrs["property"]] = attrs.get("content", "")


def parse_spotify_page(page: str, fallback: str = "") -> str:
    parser = _Meta()
    parser.feed(page)
    title = html.unescape(parser.values.get("og:title") or fallback)
    description = html.unescape(parser.values.get("og:description", ""))
    parts = [part.strip() for part in description.split("·")]
    artist = parser.values.get("music:musician_description", "")
    if not artist and len(parts) >= 3 and parts[2].lower() in {"song", "música"}:
        artist = parts[0]
    return f"{title} {artist}".strip()


class _SpotifyRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = (urlsplit(newurl).hostname or "").lower()
        if urlsplit(newurl).scheme != "https" or (
            host != "spotify.com" and not host.endswith(".spotify.com")
        ):
            raise MusicError("Redirecionamento do Spotify inválido.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read(url):
    opener = build_opener(_SpotifyRedirect())
    with opener.open(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=8) as response:
        data = response.read(1_000_001)
        if len(data) > 1_000_000:
            raise MusicError("Resposta do Spotify excedeu o limite.")
        return data.decode("utf-8", errors="replace")


async def spotify_query(url: str) -> str:
    if classify(url) != LinkKind.SPOTIFY_TRACK:
        raise MusicError("Link de faixa do Spotify inválido.")
    track_id = urlsplit(url).path.strip("/").split("/")[1]
    page_url = f"https://open.spotify.com/track/{track_id}"
    try:
        fallback = ""
        endpoint = "https://open.spotify.com/oembed" + "?url=" + page_url
        with contextlib.suppress(Exception):
            fallback = json.loads(await asyncio.to_thread(_read, endpoint)).get("title", "")
        try:
            result = parse_spotify_page(await asyncio.to_thread(_read, page_url), fallback)
        except Exception:
            result = fallback
        if not result:
            raise ValueError
        return result
    except Exception as exc:
        raise MusicError("Não foi possível consultar a faixa no Spotify.") from exc


class SpotifyClient:
    async def query(self, url: str) -> str:
        return await spotify_query(url)
