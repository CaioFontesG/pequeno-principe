import asyncio

import pytest

from pequeno_principe.domain.deals import Deal, match_deal, renewed, title_key, top_deals
from pequeno_principe.infra import openxbl_deals
from pequeno_principe.infra.openxbl import OpenXblProvider
from pequeno_principe.infra.openxbl_deals import OpenXblDeals, map_deals
from pequeno_principe.infra.steam_store import SteamStoreDeals, map_specials
from pequeno_principe.ports.deals import DealsProvider
from pequeno_principe.ports.game_stats import GameRateLimited, GameUnavailable


class Response:
    def __init__(self, data, status=200, headers=None):
        self.data, self.status, self.headers = data, status, headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self, **kwargs):
        return self.data


class Session:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)


class Limiter:
    def __init__(self):
        self.delays = []

    async def acquire(self):
        pass

    def defer(self, delay):
        self.delays.append(delay)


class Budget:
    def try_acquire(self, priority):
        return True

    def observe(self, headers):
        pass


def steam_item(**changes):
    return {
        "id": 123,
        "type": 0,
        "name": "Jogo Solar",
        "discounted": True,
        "discount_percent": 50,
        "original_price": 2000,
        "final_price": 1000,
        "currency": "BRL",
        "discount_expiration": 123456,
        **changes,
    }


def xbox_data():
    price = {
        "skuId": "sku1",
        "availabilityId": "availability1",
        "msrp": 20.0,
        "listPrice": 10.0,
        "currency": "BRL",
        "discountPercentage": 50,
        "endDateUtc": "2026-01-01T00:00:00Z",
        "eligibilityInfo": {"eligibility": "None", "type": "Unknown"},
    }
    return {
        "productSummaries": [
            {
                "productId": "fake1",
                "title": "Jogo Solar",
                "specificPrices": {"purchaseable": [price]},
            }
        ],
        "skuSummaries": [{"skuId": "sku1", "productId": "fake1"}],
        "availabilitySummaries": [{"availabilityId": "availability1"}],
        "channels": [],
    }


def test_domain():
    def deal(name, discount, ident):
        return Deal("steam", ident, name, 100, 50, discount, "https://example.org")

    base = deal("Elden Ring", 20, "1")
    edition = deal("ELDEN RING™ Deluxe Edition", 70, "2")
    night = deal("Elden Ring Nightreign", 90, "3")
    assert title_key(edition.name) == title_key(base.name) != title_key(night.name)
    assert title_key("Árvore: Edição Definitiva Xbox One") == "arvore"
    assert title_key("PC") == "pc"
    assert match_deal("elden ring", [edition, night, base]) == base
    assert match_deal("Elden Ring Gold Edition", [night, edition]) == edition
    assert match_deal("Elden Ring", [night]) is None
    assert top_deals([base, night, deal("Outro", 80, "3")]) == [night, base]
    assert not renewed(set(), None)
    assert renewed({1, 2}, None) and renewed({1, 2}, {1})
    assert not renewed({1, 2, 3}, {1, 2})


def test_xbox_mapper_variants(caplog, monkeypatch):
    monkeypatch.setattr(openxbl_deals, "_empty_deals_warned", False)
    data = xbox_data()
    prices = data["productSummaries"][0]["specificPrices"]["purchaseable"]
    price = prices[0]
    prices.extend(
        [
            {**price, "discountPercentage": 90, "eligibilityInfo": {"eligibility": "subscriber"}},
            {**price, "discountPercentage": 60, "listPrice": 7.99},
        ]
    )
    deal = map_deals(data)[0]
    assert (deal.list_price, deal.price, deal.discount) == (2000, 799, 60)
    assert deal.ends_at == 1767225600
    assert deal.url == "https://www.xbox.com/pt-BR/games/store/p/fake1"
    for value in ("invalid", "9999-12-31T00:00:00Z"):
        prices[1:] = []
        price["endDateUtc"] = value
        assert map_deals(data)[0].ends_at is None
    assert map_deals({"productSummaries": [{"unknown": "secret"}, {"other": "value"}]}) == []
    assert len(caplog.records) == 1
    assert "unknown" in caplog.text and "secret" not in caplog.text
    caplog.clear()
    price["eligibilityInfo"] = {"type": "subscriber"}
    assert map_deals(data)
    assert not caplog.records
    with pytest.raises(GameUnavailable):
        map_deals({})


@pytest.mark.parametrize(
    "info",
    [
        {"eligibility": "none"},
        {"eligibility": "  NoNe  "},
        {"eligibility": ""},
        {"eligibility": None},
        {},
        None,
        "invalid",
    ],
)
def test_xbox_public_eligibility(info):
    data = xbox_data()
    data["productSummaries"][0]["specificPrices"]["purchaseable"][0]["eligibilityInfo"] = info
    assert map_deals(data)


def test_xbox_public_eligibility_absent():
    data = xbox_data()
    del data["productSummaries"][0]["specificPrices"]["purchaseable"][0]["eligibilityInfo"]
    assert map_deals(data)


def test_xbox_empty_deals_warning_counts_and_keys(caplog, monkeypatch):
    monkeypatch.setattr(openxbl_deals, "_empty_deals_warned", False)
    data = xbox_data()
    product = data["productSummaries"][0]
    price = product["specificPrices"]["purchaseable"][0]
    price["eligibilityInfo"] = {"eligibility": "secret-subscriber"}
    product["specificPrices"]["purchaseable"].append(
        {**price, "listPrice": 20, "eligibilityInfo": {"eligibility": "None"}}
    )

    assert map_deals(data) == []
    assert map_deals(data) == []
    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    assert "produtos=1, purchaseable=2, ignorados como exclusivos=1" in message
    assert "productId" in message and "eligibilityInfo" in message
    assert "fake1" not in message and "secret-subscriber" not in message


def test_steam_mappers_and_search():
    data = {
        "specials": {
            "items": [
                steam_item(),
                steam_item(id=124, type=1),
                steam_item(id=125, discounted=False),
                {},
                steam_item(currency="USD"),
            ]
        }
    }
    assert [d.product_id for d in map_specials(data)] == ["app:123", "sub:124"]
    session = Session(
        Response(
            {
                "total": 2,
                "items": [
                    {"id": 1, "type": "app", "name": "Jogo Solar Deluxe Edition"},
                    {"id": 2, "type": "app", "name": "Jogo Solar"},
                ],
            }
        ),
        Response(
            {
                "2": {
                    "success": True,
                    "data": {
                        "price_overview": {
                            "currency": "BRL",
                            "initial": 100,
                            "final": 50,
                            "discount_percent": 50,
                        }
                    },
                },
                "3": {"success": True, "data": []},
            }
        ),
    )
    provider = SteamStoreDeals(session=session, limiter=Limiter())
    assert asyncio.run(provider.find("jogo solar")) == ("app:2", "Jogo Solar")
    assert (
        len(
            asyncio.run(
                provider.prices({"app:2": "Jogo Solar", "app:3": "Outro", "sub:4": "Pacote"})
            )
        )
        == 1
    )


def test_steam_rate_limit():
    limiter = Limiter()
    provider = SteamStoreDeals(
        session=Session(Response(None, 429, {"Retry-After": "7"})), limiter=limiter
    )
    with pytest.raises(GameRateLimited):
        asyncio.run(provider.deals())
    assert limiter.delays == [7]


@pytest.mark.parametrize("platform", ["steam", "xbox"])
def test_provider_contract(platform):
    if platform == "steam":
        provider: DealsProvider = SteamStoreDeals(
            session=Session(Response({"specials": {"items": [steam_item()]}})), limiter=Limiter()
        )
    else:
        provider = OpenXblDeals(
            OpenXblProvider("fake", Budget(), session=Session(Response(xbox_data())))
        )
    deals = asyncio.run(provider.deals())
    assert deals
    assert all(
        d.platform == platform
        and d.price < d.list_price
        and 1 <= d.discount <= 100
        and d.url.startswith("https://")
        for d in deals
    )
