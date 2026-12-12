import asyncio
import json
import re
import time
from contextlib import suppress
from pathlib import Path

import aiohttp


class CommunityDragonNames:
    URL = "https://raw.communitydragon.org/latest/cdragon/tft/pt_br.json"

    def __init__(self, cache_dir: Path, *, session=None, ttl=86400, max_entries=10000):
        self.path = cache_dir / "tft-names-pt-br.json"
        self.session = session
        self.ttl = ttl
        self.max_entries = max_entries
        self._names = None
        self._expires = 0.0
        self._lock = asyncio.Semaphore(1)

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

    async def _download(self):
        async def fetch(session):
            async with session.get(self.URL, timeout=aiohttp.ClientTimeout(total=10)) as response:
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
        async with self._lock:
            if self._names is None or time.monotonic() >= self._expires:
                data = await asyncio.to_thread(self._read)
                if data is None:
                    try:
                        data = await self._download()
                    except aiohttp.ClientError, TimeoutError, ValueError:
                        data = {}
                    else:
                        with suppress(OSError):
                            await asyncio.to_thread(self._write, data)
                self._names = self._parse(data, self.max_entries)
                self._expires = time.monotonic() + (self.ttl if data else min(self.ttl, 60))
            return (
                self._names.get((kind, identifier.casefold()))
                or re.sub(r"[_-]+", " ", identifier).strip()
            )
