import logging
import uuid

import aiohttp

from pequeno_principe.infra.openxbl_mappers import catalog_image, mapping, sequence
from pequeno_principe.infra.ttl_cache import TtlCache

logger = logging.getLogger(__name__)


class XboxStoreCovers:
    def __init__(self, session=None):
        self.session = session
        self.positive = TtlCache(86400, 128)
        self.negative = TtlCache(600, 128)
        self.warned = False

    async def _fetch(self, session, ids):
        async with session.get(
            "https://displaycatalog.mp.microsoft.com/v7.0/products",
            params={
                "bigIds": ",".join(ids),
                "market": "BR",
                "languages": "pt-BR",
                "MS-CV": uuid.uuid4().hex,
            },
            timeout=aiohttp.ClientTimeout(total=3),
        ) as response:
            if response.status != 200:
                raise ValueError("catalog unavailable")
            return await response.json(content_type=None)

    async def covers(self, product_ids: list[str]) -> dict[str, str]:
        ids = list(dict.fromkeys(product_ids))[:20]
        result = {key: value for key in ids if (value := self.positive.get(key))}
        missing = [key for key in ids if key not in result and not self.negative.get(key)]
        if not missing:
            return result
        try:
            if self.session is None:
                async with aiohttp.ClientSession() as session:
                    data = await self._fetch(session, missing)
            else:
                data = await self._fetch(self.session, missing)
            for item in sequence(mapping(data).get("Products")):
                item = mapping(item)
                key = item.get("ProductId")
                props = sequence(item.get("LocalizedProperties"))
                image = catalog_image(mapping(props[0]).get("Images")) if props else None
                if key in missing and image:
                    result[key] = image
                    self.positive.put(key, image)
            for key in missing:
                if key not in result:
                    self.negative.put(key, True)
        except aiohttp.ClientError, TimeoutError, ValueError, TypeError:
            if not self.warned:
                logger.warning("Catálogo de capas Xbox indisponível")
                self.warned = True
            for key in missing:
                self.negative.put(key, True)
        return result
