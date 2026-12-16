import logging
import math
from datetime import UTC, datetime

from pequeno_principe.domain.deals import Deal
from pequeno_principe.infra.openxbl_mappers import catalog_image
from pequeno_principe.infra.request_budget import Priority
from pequeno_principe.ports.game_stats import GameUnavailable

logger = logging.getLogger(__name__)
_empty_deals_warned = False


def _is_exclusive(price):
    info = price.get("eligibilityInfo")
    if not isinstance(info, dict):
        return False
    eligibility = info.get("eligibility")
    if eligibility is None:
        return False
    if isinstance(eligibility, str):
        return eligibility.strip().casefold() not in ("", "none")
    return True


def _ends_at(value):
    if not isinstance(value, str):
        return None
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if date.year >= 9999:
            return None
        if date.tzinfo is None:
            date = date.replace(tzinfo=UTC)
        return int(date.timestamp())
    except ValueError, OverflowError, OSError:
        return None


def map_deals(data):
    global _empty_deals_warned
    if not isinstance(data, dict) or not isinstance(data.get("productSummaries"), list):
        raise GameUnavailable("marketplace/deals: HTTP 200")
    products = [p for p in data["productSummaries"] if isinstance(p, dict)]
    result = {}
    purchaseable_count = 0
    eligibility_count = 0
    first_price = None
    for product in products:
        prices = product.get("specificPrices")
        prices = prices.get("purchaseable") if isinstance(prices, dict) else None
        if not isinstance(prices, list) or not prices:
            continue
        purchaseable_count += len(prices)
        for price in prices:
            if isinstance(price, dict):
                if first_price is None:
                    first_price = price
                if _is_exclusive(price):
                    eligibility_count += 1
        product_id, name = product.get("productId"), product.get("title")
        if not isinstance(product_id, str) or not product_id:
            continue
        if not isinstance(name, str) or not name.strip():
            continue
        for price in prices:
            if not isinstance(price, dict) or _is_exclusive(price):
                continue
            full, current = price.get("msrp"), price.get("listPrice")
            if any(
                isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)
                for x in (full, current)
            ):
                continue
            if price.get("currency") != "BRL" or full <= 0 or current < 0 or current >= full:
                continue
            discount = price.get("discountPercentage")
            if (
                isinstance(discount, bool)
                or not isinstance(discount, int)
                or not 1 <= discount <= 100
            ):
                continue
            deal = Deal(
                "xbox",
                product_id,
                name,
                round(full * 100),
                round(current * 100),
                discount,
                f"https://www.xbox.com/pt-BR/games/store/p/{product_id}",
                _ends_at(price.get("endDateUtc")),
                catalog_image(product.get("Images") or product.get("images")),
            )
            if deal.price < deal.list_price and (
                product_id not in result or discount > result[product_id].discount
            ):
                result[product_id] = deal
    if products and not result and not _empty_deals_warned:
        _empty_deals_warned = True
        logger.warning(
            "marketplace/deals: nenhum deal; produtos=%d, purchaseable=%d, "
            "ignorados como exclusivos=%d; chaves do produto=%s; chaves do preço=%s",
            len(products),
            purchaseable_count,
            eligibility_count,
            sorted(products[0]),
            sorted(first_price) if first_price is not None else [],
        )
    return list(result.values())


class OpenXblDeals:
    platform = "xbox"

    def __init__(self, provider):
        self._provider = provider

    async def deals(self):
        data = await self._provider.request(
            "/marketplace/deals", Priority.GAMEPASS, "marketplace/deals"
        )
        return map_deals(data)
