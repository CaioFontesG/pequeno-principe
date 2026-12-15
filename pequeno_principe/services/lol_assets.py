import asyncio

from pequeno_principe.domain.game_assets import AssetKey
from pequeno_principe.ports.game_assets import GameAssets


async def champion_images(
    matches, assets: GameAssets | None, *, budget: float = 2
) -> dict[str, str]:
    """Resolve imagens em paralelo, com orçamento compartilhado para o lote."""
    if assets is None:
        return {}
    identifiers = {
        str(result.participant.champion) for match in matches for result in match.results
    }
    images: dict[str, str] = {}
    semaphore = asyncio.Semaphore(10)

    async def resolve(identifier: str) -> None:
        try:
            async with semaphore:
                url = await assets.resolve(AssetKey("lol_champion", identifier))
            if url:
                images[identifier] = url
        except Exception:
            pass

    try:
        async with asyncio.timeout(budget):
            await asyncio.gather(*(resolve(identifier) for identifier in identifiers))
    except TimeoutError:
        pass
    return images
