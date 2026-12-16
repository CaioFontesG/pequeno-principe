from dataclasses import replace

from pequeno_principe.bot.achievement_publisher import GamePassPresenter
from pequeno_principe.bot.deals_publisher import DealsPresenter
from pequeno_principe.bot.responses import render_card_group
from pequeno_principe.domain.cards import validate_cards
from pequeno_principe.domain.deals import Deal
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.infra.openxbl_mappers import game_pass_game
from pequeno_principe.infra.steam_store import _deal


def test_deals_grid_and_format():
    deals = [
        Deal(
            "steam",
            str(i),
            "Jogo [x]",
            10000,
            1000,
            90 - i,
            "https://x/(a)",
            1700000000,
            f"https://shared.akamai.steamstatic.com/{i}.jpg",
        )
        for i in range(4)
    ]
    card = DealsPresenter().card(("steam", deals))
    embeds = render_card_group(card)
    assert card.embed_count == len(embeds) == 4
    assert "Maior desconto" in card.description
    assert "Termina <t:1700000000:R>" in card.description
    assert "Válido até" not in card.description
    assert "~~R$ 100,00~~ **R$ 10,00** · −90%" in card.description
    assert "%28a%29" in card.description
    assert all(e.url == card.url and not e.title and not e.footer.text for e in embeds[1:])
    validate_cards([card, card])
    deals[0] = replace(deals[0], cover_url="https://x/invalid.jpg")
    filtered = DealsPresenter().card(("steam", deals))
    assert filtered.embed_count == len(render_card_group(filtered)) == 3
    assert "https://x/invalid.jpg" not in (filtered.hero_url, *filtered.extra_image_urls)


def test_steam_cover_only_for_apps():
    price = {"initial": 100, "final": 10, "discount_percent": 90, "currency": "BRL"}
    assert _deal("app:123", "Jogo", price).cover_url.endswith("/123/header.jpg")
    assert _deal("sub:123", "Jogo", price).cover_url is None


def test_game_pass_mapping_and_card():
    game = game_pass_game(
        {
            "ProductId": "ABC",
            "LocalizedProperties": [
                {
                    "ProductTitle": "Jogo",
                    "ShortDescription": "Olá",
                    "Images": [
                        {"ImagePurpose": "BoxArt", "Uri": "//store-images.s-microsoft.com/a"}
                    ],
                }
            ],
            "Properties": {"Category": "Ação"},
            "DisplaySkuAvailabilities": [
                {
                    "Sku": {
                        "Properties": {
                            "Packages": [
                                {"PlatformDependencies": [{"PlatformName": "Windows.Xbox"}]}
                            ]
                        }
                    }
                }
            ],
        }
    )
    card = GamePassPresenter().card(game)
    assert card.hero_url == "https://store-images.s-microsoft.com/a"
    assert [field[0] for field in card.fields] == ["Gênero", "Plataformas", "Loja"]
    assert not GamePassPresenter().card(GamePassGame("A", "Jogo")).fields
    assert game_pass_game({"LocalizedProperties": []}) is None
