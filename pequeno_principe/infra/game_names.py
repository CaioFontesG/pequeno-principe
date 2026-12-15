import asyncio
import json
import logging
import re
import time
from contextlib import suppress
from pathlib import Path

import aiohttp

logger = logging.getLogger(__name__)


class CommunityDragonNames:
    URL = "https://raw.communitydragon.org/latest/cdragon/tft/pt_br.json"
    CHAMPION_URL = "https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/pt_br/v1/champion-summary.json"

    def __init__(self, cache_dir: Path, *, session=None, ttl=86400, max_entries=10000):
        self.path = cache_dir / "tft-names-pt-br.json"
        self.session = session
        self.ttl = ttl
        self.max_entries = max_entries
        self._names = None
        self._costs = None
        self._expires = 0.0
        self._lock = asyncio.Semaphore(1)
        self._champion_names = None
        self._champion_expires = 0.0
        self._champion_lock = asyncio.Semaphore(1)
        self._last_catalog_warning = float("-inf")

    @staticmethod
    def _parse(data, limit):
        names = {}
        for kind, section in (("trait", "traits"), ("unit", "champions"), ("augment", "items")):
            sources = [data.get(section, [])]
            sources.extend(entry.get(section, []) for entry in data.get("setData", []))
            for source in sources:
                for item in source:
                    identifier, name = item.get("apiName"), item.get("name")
                    if identifier and name and len(names) < limit:
                        names[(kind, identifier.casefold())] = name
        return names

    @staticmethod
    def _parse_costs(data, limit):
        costs = {}
        sources = [data.get("champions", [])]
        sources.extend(entry.get("champions", []) for entry in data.get("setData", []))
        for source in sources:
            for item in source:
                identifier, cost = item.get("apiName"), item.get("cost")
                if isinstance(identifier, str) and identifier and type(cost) is int:
                    key = identifier.casefold()
                    if key in costs or len(costs) < limit:
                        costs[key] = cost
        return costs

    async def _download(self, url=None):
        async def fetch(session):
            async with session.get(
                url or self.URL, timeout=aiohttp.ClientTimeout(total=5)
            ) as response:
                response.raise_for_status()
                return await response.json()

        if self.session:
            return await fetch(self.session)
        async with aiohttp.ClientSession() as session:
            return await fetch(session)

    def _read(self):
        try:
            if time.time() - self.path.stat().st_mtime < self.ttl:
                return json.loads(self.path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            pass
        return None

    def _write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    async def resolve(self, kind: str, identifier: str) -> str:
        if kind == "champion":
            return await self._resolve_champion(str(identifier))
        async with self._lock:
            await self._load_tft()
            return (
                self._names.get((kind, identifier.casefold()))
                or re.sub(r"[_-]+", " ", identifier).strip()
            )

    async def cost(self, unit_api_name: str) -> int | None:
        async with self._lock:
            await self._load_tft()
            return self._costs.get(unit_api_name.casefold())

    async def cost_for(self, api_name: str) -> int | None:
        return await self.cost(api_name)

    async def _load_tft(self):
        if self._names is not None and time.monotonic() < self._expires:
            return
        data = await asyncio.to_thread(self._read)
        if data is None:
            try:
                data = await self._download()
            except aiohttp.ClientError, TimeoutError, ValueError:
                data = {}
                now = time.monotonic()
                if now - self._last_catalog_warning >= 3600:
                    logger.warning("Catálogo de unidades do TFT indisponível")
                    self._last_catalog_warning = now
            else:
                with suppress(OSError):
                    await asyncio.to_thread(self._write, data)
        self._names = self._parse(data, self.max_entries)
        self._costs = self._parse_costs(data, self.max_entries)
        self._expires = time.monotonic() + (self.ttl if data else min(self.ttl, 60))

    async def _resolve_champion(self, identifier):
        async with self._champion_lock:
            if self._champion_names is None or time.monotonic() >= self._champion_expires:
                path = self.path.with_name("lol-champions-pt-br.json")

                def read():
                    try:
                        if time.time() - path.stat().st_mtime < self.ttl:
                            return json.loads(path.read_text(encoding="utf-8"))
                    except OSError, ValueError:
                        pass
                    return None

                data = await asyncio.to_thread(read)
                if data is None:
                    try:
                        data = await self._download(self.CHAMPION_URL)
                    except aiohttp.ClientError, TimeoutError, ValueError:
                        data = []
                    else:

                        def write():
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

                        with suppress(OSError):
                            await asyncio.to_thread(write)
                names = {}
                for item in data[: self.max_entries] if isinstance(data, list) else []:
                    if item.get("name") and item.get("id", -1) >= 0:
                        for key in (str(item["id"]), item.get("alias", "")):
                            if key:
                                names[key.casefold()] = item["name"]
                self._champion_names = names
                self._champion_expires = time.monotonic() + (
                    self.ttl if names else min(self.ttl, 60)
                )
            return self._champion_names.get(identifier.casefold(), identifier)
