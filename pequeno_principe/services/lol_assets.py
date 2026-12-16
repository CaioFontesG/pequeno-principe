import asyncio

from pequeno_principe.domain.game_assets import AssetKey
from pequeno_principe.ports.game_assets import GameAssets


async def champion_images(
    matches, assets: GameAssets | None, *, budget: float = 2
) -> dict[str, str]:
    """Resolve imagens em paralelo, com orçamento compartilhado para o lote."""
    identifiers = {
        str(result.participant.champion) for match in matches for result in match.results
    }
    return await champion_images_by_id(identifiers, assets, budget=budget)


async def champion_images_by_id(identifiers, assets: GameAssets | None, *, budget: float = 2):
    return await images_by_id(identifiers, assets, "lol_champion", budget=budget)


async def images_by_id(identifiers, assets: GameAssets | None, kind: str, *, budget: float = 2):
    if assets is None:
        return {}
    identifiers = {str(identifier) for identifier in identifiers if identifier}
    images: dict[str, str] = {}
    semaphore = asyncio.Semaphore(10)
    deadline = asyncio.get_running_loop().time() + budget

    async def resolve(identifier: str) -> None:
        try:
            async with semaphore:
                key = AssetKey(kind, identifier)
                resolver = getattr(assets, "resolve_with_timeout", None)
                url = (
                    await resolver(key, max(0, deadline - asyncio.get_running_loop().time()))
                    if resolver is not None
                    else await assets.resolve(key)
                )
            if url:
                images[identifier] = url
        except Exception:
            pass

    try:
        # Give adapters time to handle their own deadline and return stale data.
        async with asyncio.timeout(budget + 0.1):
            await asyncio.gather(*(resolve(identifier) for identifier in identifiers))
    except TimeoutError:
        pass
    return images
