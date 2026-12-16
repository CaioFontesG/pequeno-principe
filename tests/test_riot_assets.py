import asyncio
import json
from types import SimpleNamespace

import aiohttp
import pytest

from pequeno_principe.domain.game_assets import AssetKey
from pequeno_principe.infra.riot_assets import DataDragonAssets, TftDataDragonAssets
from pequeno_principe.services.lol_assets import champion_images


def payload():
    return {
        "data": {
            name: {"id": name, "key": key, "image": {"full": image}}
            for name, key, image in (
                ("Kaisa", "145", "Kaisa.png"),
                ("Nunu", "20", "Nunu.png"),
                ("MonkeyKing", "62", "MonkeyKing.png"),
            )
        }
    }


class Response:
    def __init__(self, data):
        self.data = data

    async def __aenter__(self):
        if isinstance(self.data, Exception):
            raise self.data
        if self.data == "slow":
            await asyncio.sleep(1)
        return self

    async def __aexit__(self, *args):
        pass

    def raise_for_status(self):
        pass

    async def read(self):
        return json.dumps(self.data).encode()


class Session:
    def __init__(self):
        self.calls = []
        self.version = ["15.2.1", "15.1.1"]
        self.pt = payload()
        self.en = payload()

    def get(self, url):
        self.calls.append(url)
        data = (
            self.version
            if url.endswith("versions.json")
            else (self.pt if "/pt_BR/" in url else self.en)
        )
        return Response(data)


def key(identifier):
    return AssetKey("lol_champion", identifier)


@pytest.mark.parametrize(
    ("identifier", "filename"),
    [
        ("145", "Kaisa.png"),
        ("Kaisa", "Kaisa.png"),
        ("Nunu", "Nunu.png"),
        ("20", "Nunu.png"),
        ("MonkeyKing", "MonkeyKing.png"),
        ("62", "MonkeyKing.png"),
    ],
)
async def test_canonical_and_numeric_ids(identifier, filename):
    session = Session()
    assets = DataDragonAssets(session=session)
    assert await assets.resolve(key(identifier)) == (
        f"https://ddragon.leagueoflegends.com/cdn/15.2.1/img/champion/{filename}"
    )
    assert len(session.calls) == 2


async def test_new_build_and_failed_refresh_keeps_previous_catalog():
    session = Session()
    assets = DataDragonAssets(session=session, ttl=0)
    old = await assets.resolve(key("145"))
    session.version = ["15.3.1"]
    assert "15.3.1" in await assets.resolve(key("145"))
    session.version = aiohttp.ClientConnectionError()
    assert "15.3.1" in await assets.resolve(key("145"))
    assert old != await assets.resolve(key("145"))
    assert len(session.calls) == 5


async def test_locale_fallback_and_invalid_data():
    session = Session()
    session.pt = aiohttp.ClientConnectionError()
    assets = DataDragonAssets(session=session)
    assert await assets.resolve(key("Kaisa"))
    assert len(session.calls) == 3
    session = Session()
    session.pt = session.en = {"data": {"bad": {}}}
    assert await DataDragonAssets(session=session).resolve(key("Kaisa")) is None


async def test_timeout_and_negative_cache():
    session = Session()
    session.version = "slow"
    assets = DataDragonAssets(session=session, timeout=0.01)
    assert await assets.resolve(key("145")) is None
    assert await assets.resolve(key("62")) is None
    assert len(session.calls) == 1


async def test_batch_timeout_keeps_stale_catalog_and_negative_cache():
    session = Session()
    assets = DataDragonAssets(session=session, ttl=0, timeout=2)
    old = await assets.resolve(key("145"))
    session.version = "slow"
    match = SimpleNamespace(results=[SimpleNamespace(participant=SimpleNamespace(champion="145"))])
    assert await champion_images((match,), assets, budget=0.01) == {"145": old}
    assert await champion_images((match,), assets, budget=0.01) == {"145": old}
    assert len(session.calls) == 3


async def test_unknown_is_cached_and_unsupported_kind_does_not_fetch():
    session = Session()
    assets = DataDragonAssets(session=session)
    assert await assets.resolve(AssetKey("tft", "145")) is None
    assert await assets.resolve(key("unknown")) is None
    assert await assets.resolve(key("unknown")) is None
    assert len(session.calls) == 2


async def test_expired_negative_entry_refreshes_catalog():
    session = Session()
    assets = DataDragonAssets(session=session, negative_ttl=0)
    assert await assets.resolve(key("Ahri")) is None
    session.pt["data"]["Ahri"] = {"id": "Ahri", "key": "103", "image": {"full": "Ahri.png"}}
    assert (await assets.resolve(key("Ahri"))).endswith("/Ahri.png")
    assert len(session.calls) == 4


async def test_tft_catalog_safe_mapping_and_negative_cache():
    session = Session()
    session.pt = {
        "data": {
            "one": {"apiName": "TFT_Set_Ahri", "image": {"full": "Ahri.png"}},
            "two": {"apiName": "TFT_Set_Lux", "icon": "Lux.png"},
            "bad": {"apiName": "bad", "image": {"full": "../bad.png"}},
        }
    }
    assets = TftDataDragonAssets(session=session)
    assert (await assets.resolve(AssetKey("tft_unit", "tft_set_ahri"))).endswith(
        "/img/tft-champion/Ahri.png"
    )
    assert (await assets.resolve(AssetKey("tft_unit", "tft_set_lux"))).endswith(
        "/img/tft-champion/Lux.png"
    )
    assert await assets.resolve(AssetKey("tft_unit", "bad")) is None
    assert await assets.resolve(AssetKey("tft_unit", "bad")) is None
    assert len(session.calls) == 2


async def test_tft_failure_and_locale_fallback():
    session = Session()
    session.pt = aiohttp.ClientConnectionError()
    session.en = {"data": {"TFT_Ahri": {"image": {"full": "Ahri.png"}}}}
    assets = TftDataDragonAssets(session=session)
    assert await assets.resolve(AssetKey("tft_unit", "TFT_Ahri"))
    assert len(session.calls) == 3
    session = Session()
    session.version = "slow"
    assets = TftDataDragonAssets(session=session, timeout=0.01)
    assert await assets.resolve(AssetKey("tft_unit", "TFT_Ahri")) is None
    assert await assets.resolve(AssetKey("tft_unit", "TFT_Other")) is None
    assert len(session.calls) == 1


async def test_tft_empty_refresh_falls_back_and_preserves_old_catalog():
    session = Session()
    session.pt = {"data": {"Gnar": {"image": {"icon": "icon.png", "full": "full.png"}}}}
    assets = TftDataDragonAssets(session=session, ttl=0, negative_ttl=0)
    unit = AssetKey("tft_unit", "Gnar")
    old = await assets.resolve(unit)
    assert old.endswith("/icon.png")
    session.pt = {"data": {"Gnar": {}}}
    session.en = {"data": {"Gnar": {"image": {"full": "fallback.png"}}}}
    assert (await assets.resolve(unit)).endswith("/fallback.png")
    session.en = session.pt
    assert (await assets.resolve(unit)).endswith("/fallback.png")
