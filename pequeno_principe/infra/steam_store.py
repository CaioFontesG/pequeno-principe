import aiohttp

from pequeno_principe.domain.deals import Deal, title_key
from pequeno_principe.infra.game_http import SlidingWindowLimiter, retry_after
from pequeno_principe.ports.game_stats import GameRateLimited, GameUnavailable


def _number(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _deal(product_id, name, price, *, ends_at=None):
    if not isinstance(price, dict) or not isinstance(name, str) or not name.strip():
        return None
    initial, final, discount = (
        price.get("initial"),
        price.get("final"),
        price.get("discount_percent"),
    )
    if (
        price.get("currency") != "BRL"
        or not all(_number(x) for x in (initial, final, discount))
        or not 0 <= final < initial
        or not 1 <= discount <= 100
    ):
        return None
    kind, ident = product_id.split(":")
    return Deal(
        "steam",
        product_id,
        name,
        initial,
        final,
        discount,
        f"https://store.steampowered.com/{kind}/{ident}/",
        ends_at,
        f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{ident}/header.jpg"
        if kind == "app"
        else None,
    )


def map_specials(data):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("specials"), dict)
        or not isinstance(data["specials"].get("items"), list)
    ):
        raise GameUnavailable("Resposta Steam inválida")
    result = []
    for item in data["specials"]["items"]:
        if not isinstance(item, dict) or not _number(item.get("id")) or item["id"] <= 0:
            continue
        kind = item.get("type")
        if not _number(kind) or kind not in (0, 1) or item.get("discounted") is not True:
            continue
        expiry = item.get("discount_expiration")
        expiry = expiry if _number(expiry) and expiry > 0 else None
        deal = _deal(
            f"{'app' if kind == 0 else 'sub'}:{item['id']}",
            item.get("name"),
            {
                "initial": item.get("original_price"),
                "final": item.get("final_price"),
                "discount_percent": item.get("discount_percent"),
                "currency": item.get("currency"),
            },
            ends_at=expiry,
        )
        if deal:
            result.append(deal)
    return result


class SteamStoreDeals:
    platform = "steam"

    def __init__(self, *, session=None, limiter=None):
        self._session = session
        self._limiter = limiter or SlidingWindowLimiter(windows=((1, 2), (60, 600)))

    async def _fetch(self, session, path, params):
        async with session.get(
            "https://store.steampowered.com/api/" + path,
            params=params,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as response:
            if response.status == 429:
                self._limiter.defer(retry_after(response.headers, 600))
                raise GameRateLimited("Limite Steam atingido")
            if response.status != 200:
                raise GameUnavailable("Serviço Steam indisponível")
            return await response.json(content_type=None)

    async def _request(self, path, params):
        await self._limiter.acquire()
        try:
            if self._session is not None:
                return await self._fetch(self._session, path, params)
            async with aiohttp.ClientSession() as session:
                return await self._fetch(session, path, params)
        except aiohttp.ClientError, TimeoutError, ValueError, TypeError:
            raise GameUnavailable("Serviço Steam indisponível") from None

    async def deals(self):
        return map_specials(
            await self._request("featuredcategories", {"cc": "br", "l": "brazilian"})
        )

    async def find(self, name):
        data = await self._request("storesearch/", {"term": name, "cc": "br", "l": "brazilian"})
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("items"), list)
            or not _number(data.get("total"))
        ):
            raise GameUnavailable("Resposta Steam inválida")
        items = [
            x
            for x in data["items"]
            if isinstance(x, dict)
            and x.get("type") == "app"
            and _number(x.get("id"))
            and x["id"] > 0
            and isinstance(x.get("name"), str)
            and x["name"].strip()
        ]
        exact = " ".join(name.casefold().split())
        match = next((x for x in items if " ".join(x["name"].casefold().split()) == exact), None)
        key = title_key(name)
        if match is None and key:
            match = next((x for x in items if title_key(x["name"]) == key), None)
        return (f"app:{match['id']}", match["name"]) if match else None

    async def prices(self, products):
        ids = [
            key[4:]
            for key in products
            if key.startswith("app:")
            and key[4:].isascii()
            and key[4:].isdecimal()
            and int(key[4:]) > 0
        ]
        result = []
        for start in range(0, len(ids), 50):
            chunk = ids[start : start + 50]
            data = await self._request(
                "appdetails", {"appids": ",".join(chunk), "cc": "br", "filters": "price_overview"}
            )
            if not isinstance(data, dict):
                raise GameUnavailable("Resposta Steam inválida")
            for ident in chunk:
                item = data.get(ident)
                if (
                    not isinstance(item, dict)
                    or item.get("success") is not True
                    or not isinstance(item.get("data"), dict)
                ):
                    continue
                product_id = "app:" + ident
                deal = _deal(product_id, products[product_id], item["data"].get("price_overview"))
                if deal:
                    result.append(deal)
        return result
