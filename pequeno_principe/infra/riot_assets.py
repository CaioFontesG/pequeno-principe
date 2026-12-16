import asyncio
import json
import logging
import re
import time
from collections import OrderedDict

import aiohttp

from pequeno_principe.domain.game_assets import AssetKey
from pequeno_principe.warning_limiter import WarningLimiter

logger = logging.getLogger(__name__)


def _version(raw: bytes) -> str:
    data = json.loads(raw)
    if not isinstance(data, list) or not data or not isinstance(data[0], str):
        raise ValueError("Versões inválidas")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", data[0]):
        raise ValueError("Versão inválida")
    return data[0]


def _catalog(raw: bytes, version: str, limit: int) -> dict[str, str]:
    data = json.loads(raw)
    champions = data.get("data") if isinstance(data, dict) else None
    if not isinstance(champions, dict) or not champions or len(champions) * 2 > limit:
        raise ValueError("Catálogo inválido")
    result = {}
    for item in champions.values():
        if not isinstance(item, dict):
            raise ValueError("Campeão inválido")
        canonical, numeric, image = item.get("id"), item.get("key"), item.get("image")
        filename = image.get("full") if isinstance(image, dict) else None
        if (
            not isinstance(canonical, str)
            or not re.fullmatch(r"[A-Za-z0-9]+", canonical)
            or not isinstance(numeric, str)
            or not numeric.isascii()
            or not numeric.isdigit()
            or not isinstance(filename, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]+\.png", filename)
        ):
            raise ValueError("Imagem de campeão inválida")
        url = f"https://ddragon.leagueoflegends.com/cdn/{version}/img/champion/{filename}"
        result[canonical.casefold()] = url
        result[numeric] = url
    return result


class DataDragonAssets:
    BASE = "https://ddragon.leagueoflegends.com"
    kind = "lol_champion"

    def __init__(self, *, session=None, ttl=86400, negative_ttl=60, max_entries=4096, timeout=2):
        self.session = session
        self.ttl = ttl
        self.negative_ttl = negative_ttl
        self.max_entries = max_entries
        self.timeout = timeout
        self._catalog: dict[str, str] = {}
        self._expires = 0.0
        self._retry_at = 0.0
        self._missing: OrderedDict[str, float] = OrderedDict()
        self._lock = asyncio.Lock()
        self._warning = WarningLimiter(logger)

    async def _get(self, session, url):
        async with session.get(url) as response:
            response.raise_for_status()
            return await response.read()

    async def _load(self, session):
        raw = await self._get(session, f"{self.BASE}/api/versions.json")
        version = await asyncio.to_thread(_version, raw)
        for locale in ("pt_BR", "en_US"):
            try:
                url = f"{self.BASE}/cdn/{version}/data/{locale}/champion.json"
                raw = await self._get(session, url)
                return await asyncio.to_thread(_catalog, raw, version, self.max_entries)
            except aiohttp.ClientError, ValueError, TypeError:
                if locale == "en_US":
                    raise
        raise ValueError("Catálogo indisponível")

    async def resolve(self, key: AssetKey) -> str | None:
        return await self.resolve_with_timeout(key, self.timeout)

    async def resolve_with_timeout(self, key: AssetKey, budget: float) -> str | None:
        if key.kind != self.kind or not isinstance(key.id, str) or not key.id:
            return None
        identifier = key.id.casefold()
        try:
            async with asyncio.timeout(min(self.timeout, max(0, budget))):
                async with self._lock:
                    now = time.monotonic()
                    missing_expired = (
                        identifier in self._missing and now >= self._missing[identifier]
                    )
                    if (now >= self._expires or missing_expired) and now >= self._retry_at:
                        try:
                            if self.session is not None:
                                catalog = await self._load(self.session)
                            else:
                                async with aiohttp.ClientSession() as session:
                                    catalog = await self._load(session)
                        except aiohttp.ClientError, ValueError, TypeError:
                            self._retry_at = time.monotonic() + self.negative_ttl
                            self._warning.warn("Catálogo de imagens indisponível")
                        else:
                            self._catalog = catalog
                            self._expires = time.monotonic() + self.ttl
                            self._retry_at = 0.0
                            self._missing.clear()
                    result = self._catalog.get(identifier)
                    if result is None and identifier not in self._missing:
                        self._missing[identifier] = time.monotonic() + self.negative_ttl
                        if len(self._missing) > self.max_entries:
                            self._missing.popitem(last=False)
                    return result
        except TimeoutError:
            self._retry_at = time.monotonic() + self.negative_ttl
            self._warning.warn("Catálogo de imagens indisponível")
            return self._catalog.get(identifier)


def _tft_catalog(raw: bytes, version: str, limit: int) -> dict[str, str]:
    data = json.loads(raw)
    units = data.get("data") if isinstance(data, dict) else None
    if not isinstance(units, dict) or not units or len(units) > limit:
        raise ValueError("Catálogo TFT inválido")
    result = {}
    for catalog_key, unit in units.items():
        if not isinstance(unit, dict):
            continue
        identifier = unit.get("apiName") or unit.get("id") or catalog_key
        image = unit.get("image")
        candidates = (
            (image.get("icon"), image.get("full"), unit.get("icon"))
            if isinstance(image, dict)
            else (unit.get("icon"),)
        )
        filename = next(
            (
                value
                for value in candidates
                if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]+\.png", value)
            ),
            None,
        )
        if filename is None:
            continue
        url = f"https://ddragon.leagueoflegends.com/cdn/{version}/img/tft-champion/{filename}"
        if isinstance(identifier, str) and re.fullmatch(r"[A-Za-z0-9_]+", identifier):
            result[identifier.casefold()] = url
    if not result:
        raise ValueError("Catálogo TFT sem imagens utilizáveis")
    return result


class TftDataDragonAssets(DataDragonAssets):
    """Catálogo independente de unidades; IDs não encontrados não produzem imagem."""

    kind = "tft_unit"

    async def _load(self, session):
        raw = await self._get(session, f"{self.BASE}/api/versions.json")
        version = await asyncio.to_thread(_version, raw)
        for locale in ("pt_BR", "en_US"):
            try:
                raw = await self._get(
                    session, f"{self.BASE}/cdn/{version}/data/{locale}/tft-champion.json"
                )
                return await asyncio.to_thread(_tft_catalog, raw, version, self.max_entries)
            except aiohttp.ClientError, ValueError, TypeError:
                if locale == "en_US":
                    raise
        raise ValueError("Catálogo indisponível")
